"""Smart tune: measures the user's real network and recommends settings.

Everything here is measured, not guessed:
  1. direct TCP RTT / jitter / loss  -> timeouts, concurrency, retries, MTU
  2. UDP DNS latency of several resolvers -> fastest direct DNS
  3. server reachability & jitter    -> auto-select interval / tolerance / group size
  4. A/B real-delay test with and without TLS Fragment (needs sing-box core)
  5. A/B test of Mux (connection reuse)
"""
import os, socket, statistics, struct, time, random, dataclasses
from concurrent.futures import ThreadPoolExecutor
from .pinger import tcp_ping, real_delay
from .config_builder import build_test_config
from .core_runner import Core, start_pruned
from .utils import free_port

PROBES = [("1.1.1.1", 443), ("8.8.8.8", 443), ("9.9.9.9", 443), ("208.67.222.222", 443)]
DNS_CANDIDATES = ["1.1.1.1", "8.8.8.8", "9.9.9.9", "208.67.222.222", "94.140.14.14", "178.22.122.100", "185.51.200.2"]


class Cancelled(Exception):
    pass


def _tcp_rtt(ip, port, timeout=1.5):
    t = time.perf_counter()
    try:
        s = socket.create_connection((ip, port), timeout)
        ms = (time.perf_counter() - t) * 1000
        s.close()
        return ms
    except Exception:
        return None


def measure_network(samples=8):
    def one(ep):
        return [_tcp_rtt(*ep) for _ in range(samples)]
    with ThreadPoolExecutor(len(PROBES)) as ex:
        runs = list(ex.map(one, PROBES))
    ok_runs = [r for r in runs if any(x is not None for x in r)]    # fully blocked endpoint != packet loss
    if not ok_runs:
        return None
    flat = [x for r in ok_runs for x in r]
    good = [x for x in flat if x is not None]
    rtt = statistics.median(good)
    jitter = statistics.pstdev(good) if len(good) > 1 else 0.0
    loss = 1 - len(good) / len(flat)
    return {"rtt": rtt, "jitter": jitter, "loss": loss}


def _dns_query_ms(server, name="www.gstatic.com", timeout=1.2):
    tid = random.randint(0, 65535)
    q = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
    for part in name.split("."):
        q += bytes([len(part)]) + part.encode()
    q += b"\x00" + struct.pack(">HH", 1, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        t = time.perf_counter()
        s.sendto(q, (server, 53))
        d, _ = s.recvfrom(512)
        if d[:2] == q[:2]:
            return (time.perf_counter() - t) * 1000
    except Exception:
        pass
    finally:
        s.close()
    return None


def measure_dns():
    def one(ip):
        r = [x for x in (_dns_query_ms(ip) for _ in range(3)) if x is not None]
        return ip, (statistics.median(r) if len(r) >= 2 else None)
    with ThreadPoolExecutor(len(DNS_CANDIDATES)) as ex:
        res = dict(ex.map(one, DNS_CANDIDATES))
    ok = {k: v for k, v in res.items() if v is not None}
    return min(ok.items(), key=lambda kv: kv[1]) if ok else None


def _with_core(st, nodes, fn):
    tmp = Core(name="tune.json")
    api, mixed = free_port(), free_port()
    try:
        start_pruned(tmp, st.core_path, build_test_config(st, nodes, api, mixed), api, st.clash_secret)
        return fn(tmp)
    finally:
        tmp.stop()


def _delay_round(st, nodes, timeout, url):
    tags = [n.id for n in nodes]
    return _with_core(st, nodes, lambda c: real_delay(c.api, st.clash_secret, tags, url, timeout, group="all", rounds=1))


def _success(res):
    v = [x for x in res.values() if x]
    return len(v), (statistics.mean(v) if v else 1e9)


def run(store, step, cancel=lambda: False):
    """step(key, status, detail): status in start|done|skip.  Returns result dict."""
    st = store.settings
    nodes_all = store.nodes(include_hidden=True)
    changes: dict = {}
    stats: dict = {}

    def chk():
        if cancel():
            raise Cancelled()

    def want(key, new, reason_key, *args):
        old = getattr(st, key)
        if old != new:
            changes[key] = {"key": key, "old": old, "new": new, "reason": reason_key, "args": args}

    # ---- 1. network
    step("net", "start", "")
    net = measure_network()
    chk()
    if net is None:
        stats.update(quality="offline", rtt=None, jitter=None, loss=None)
        step("net", "done", "offline")
        net = {"rtt": 300.0, "jitter": 80.0, "loss": 0.1}      # assume poor when we cannot see anything
    else:
        q = ("excellent" if net["rtt"] < 80 and net["loss"] < 0.01 else "good" if net["rtt"] < 200 and net["loss"] < 0.05
             else "poor" if net["rtt"] < 500 and net["loss"] < 0.15 else "bad")
        stats.update(quality=q, rtt=net["rtt"], jitter=net["jitter"], loss=net["loss"])
        step("net", "done", q)
    rtt, loss = net["rtt"], net["loss"]
    want("ping_timeout", round(min(6.0, max(1.5, rtt * 6 / 1000 + 0.8)), 1), "sm.r.ping_timeout")
    want("ping_concurrency", 500 if loss < 0.02 else 300 if loss < 0.10 else 150, "sm.r.concurrency")
    want("ping_retries", 2 if loss > 0.05 else 1, "sm.r.concurrency")
    if loss > 0.08:
        want("tun_mtu", 1400, "sm.r.mtu")

    # ---- 2. DNS
    chk(); step("dns", "start", "")
    best = measure_dns()
    if best:
        want("dns_direct", best[0], "sm.r.dns", best[0], int(best[1]))
    step("dns", "done", f"{best[0]} · {int(best[1])}ms" if best else "")

    # ---- 3. servers
    chk(); step("ping", "start", "")
    nodes = [n for n in nodes_all if not n.udp]
    alive_ids: list = []
    ranked: list = []
    if nodes:
        t = max(1.5, min(5.0, st.ping_timeout))
        res = tcp_ping(nodes, t, 500, 1)
        ranked = sorted([(v, i) for i, v in res.items() if v and v > 0])
        alive_ids = [i for _, i in ranked]
        # jitter across repeated probes of the top servers
        by_id = {n.id: n for n in nodes}
        top = [by_id[i] for i in alive_ids[:8]]
        if top:
            samples = {n.id: [] for n in top}
            for _ in range(3):
                chk()
                r = tcp_ping(top, t, 100, 0)
                for k, v in r.items():
                    if v and v > 0:
                        samples[k].append(v)
            jit = [statistics.pstdev(v) for v in samples.values() if len(v) > 1]
            sj = statistics.mean(jit) if jit else 20.0
            stats["server_jitter"] = sj
            want("auto_tolerance", int(min(200, max(30, sj * 2 + 20))), "sm.r.interval")
            want("auto_interval", "2m" if sj > 60 else "3m" if sj > 25 else "5m", "sm.r.interval")
        want("auto_top_n", int(min(30, max(5, len(alive_ids)))) if alive_ids else st.auto_top_n, "sm.r.topn")
    stats["alive"], stats["total"] = len(alive_ids), len(nodes_all)
    step("ping", "done", f"{len(alive_ids)}/{len(nodes_all)}")

    have_core = os.path.isfile(st.core_path) and bool(alive_ids)
    by_id = {n.id: n for n in nodes_all}
    probe = [by_id[i] for i in alive_ids[:10]]

    # ---- 4. fragment A/B
    chk(); step("frag", "start", "")
    tls_nodes = [n for n in probe if n.ob.get("tls", {}).get("enabled") and not n.ob["tls"].get("reality")]
    if have_core and tls_nodes:
        try:
            t = min(6.0, max(3.0, st.ping_timeout * 2))
            off = _delay_round(dataclasses.replace(st, fragment=False, mux=False), tls_nodes, t, st.test_url)
            chk()
            on = _delay_round(dataclasses.replace(st, fragment=True, mux=False), tls_nodes, t, st.test_url)
            (so, ao), (sn, an) = _success(off), _success(on)
            stats["frag"] = (so, sn, len(tls_nodes))
            use = sn > so or (sn == so and sn > 0 and an < ao * 0.85 and so < len(tls_nodes))
            want("fragment", bool(use), "sm.r.frag_on" if use else "sm.r.frag_off")
            step("frag", "done", f"{so}→{sn}/{len(tls_nodes)}")
        except Exception as e:
            step("frag", "skip", str(e)[:80])
    else:
        step("frag", "skip", "")

    # ---- 5. mux A/B
    chk(); step("mux", "start", "")
    mux_nodes = [n for n in probe if n.ob.get("type") in ("vmess", "vless", "trojan", "shadowsocks")
                 and not n.ob.get("flow") and n.ob.get("transport", {}).get("type") != "grpc"][:4]
    if have_core and mux_nodes:
        try:
            base = dataclasses.replace(st, fragment=bool(changes.get("fragment", {}).get("new", st.fragment)))
            def rounds(cfg):
                def go(core):
                    out = []
                    for _ in range(3):
                        out.append(real_delay(core.api, cfg.clash_secret, [n.id for n in mux_nodes], cfg.test_url,
                                              4.0, group=None, rounds=1))
                    return out
                return _with_core(cfg, mux_nodes, go)
            r_off = rounds(dataclasses.replace(base, mux=False))
            chk()
            r_on = rounds(dataclasses.replace(base, mux=True))
            def warm(rs):          # rounds 2-3 show connection-reuse effects
                v = [x for r in rs[1:] for x in r.values() if x]
                return (statistics.mean(v) if v else 1e9), len(v)
            (a_off, n_off), (a_on, n_on) = warm(r_off), warm(r_on)
            use = n_on >= n_off and a_on < a_off * 0.75
            want("mux", bool(use), "sm.r.mux_on" if use else "sm.r.mux_off")
            step("mux", "done", f"{int(a_off)}→{int(a_on)}ms" if a_off < 1e9 and a_on < 1e9 else "")
        except Exception as e:
            step("mux", "skip", str(e)[:80])
    else:
        step("mux", "skip", "")

    step("final", "start", "")
    step("final", "done", "")
    return {"stats": stats, "changes": list(changes.values()), "have_core": have_core, "time": int(time.time())}
