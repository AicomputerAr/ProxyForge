"""Per-server measurements that need real traffic (download speed, service reachability).

A temporary sing-box instance gets one local inbound per server, so every server is measured through its own
dedicated port (no selector switching). Big lists are processed in chunks so we never open thousands of ports."""
import math, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from .config_builder import outbound_for, dns_server
from .core_runner import Core, start_pruned
from .utils import free_port, UA

CHUNK = 24


def chunks(seq, n=CHUNK):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


@contextmanager
def node_ports(st, nodes):
    """Yields (ports {node_id: port}, api_base, secret, dropped_ids). Servers sing-box rejects are dropped."""
    ports = {n.id: free_port() for n in nodes}
    api = free_port()
    cfg = {
        "log": {"level": "error"},
        "dns": {"servers": [dns_server("d", st.dns_direct)], "strategy": st.dns_strategy},
        "inbounds": [{"type": "mixed", "tag": f"in-{n.id}", "listen": "127.0.0.1", "listen_port": ports[n.id]} for n in nodes],
        "outbounds": [outbound_for(n, st) for n in nodes] + [{"type": "direct", "tag": "direct"}],
        "route": {"rules": [{"inbound": [f"in-{n.id}"], "action": "route", "outbound": n.id} for n in nodes],
                  "final": "direct", "auto_detect_interface": True, "default_domain_resolver": "d"},
        "experimental": {"clash_api": {"external_controller": f"127.0.0.1:{api}", "secret": st.clash_secret}},
    }
    core = Core(name="nodeports.json")
    try:
        dropped = start_pruned(core, st.core_path, cfg, api, st.clash_secret)
        yield ports, core.api, st.clash_secret, dropped
    finally:
        core.stop()


def _opener(port):
    return urllib.request.build_opener(urllib.request.ProxyHandler(
        {"http": f"http://127.0.0.1:{port}", "https": f"http://127.0.0.1:{port}"}))


def _download(port, url, seconds, max_bytes, cancel):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
    t0 = time.perf_counter()
    total, start, ttfb, now = 0, None, None, t0
    with _opener(port).open(req, timeout=12) as r:
        while True:
            chunk = r.read(65536)
            now = time.perf_counter()
            if not chunk:
                break
            if start is None:                      # clock starts at first byte: excludes connection setup
                start, ttfb = now, (now - t0) * 1000
                continue
            total += len(chunk)
            if now - start >= seconds or total >= max_bytes or cancel():
                break
    if start is None or total < 20_000:
        return None
    return {"mbps": total * 8 / 1e6 / max(now - start, 1e-3), "ttfb": ttfb}


def estimate_seconds(n, st) -> int:
    return math.ceil(n / max(1, st.speed_parallel)) * (max(2, st.speed_seconds) + 2) + math.ceil(n / CHUNK) * 3


def speed_test(st, nodes, progress=None, cancel=lambda: False):
    """Returns {node_id: Mbps | None}. progress(nid, mbps, done, total)."""
    res: dict = {}
    total = len(nodes)
    lock_done = [0]

    def one(n, port):
        if cancel():
            return n.id, None
        try:
            r = _download(port, st.speed_url, max(2, st.speed_seconds), st.speed_max_mb * 1_000_000, cancel)
        except Exception:
            r = None
        return n.id, (round(r["mbps"], 2) if r else None)

    for chunk in chunks(nodes):
        if cancel():
            break
        with node_ports(st, chunk) as (ports, _api, _sec, dropped):
            todo = [n for n in chunk if n.id not in dropped]
            for d in dropped:
                res[d] = None
            with ThreadPoolExecutor(max(1, st.speed_parallel)) as ex:
                for nid, v in ex.map(lambda n: one(n, ports[n.id]), todo):
                    res[nid] = v
                    lock_done[0] += 1
                    if progress:
                        progress(nid, v, lock_done[0], total)
    return res
