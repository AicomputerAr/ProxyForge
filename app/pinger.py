"""Fast latency testing.

TCP mode : fully async, deduplicated by endpoint, DNS resolved once per host, bounded concurrency.
Real mode: sing-box does the work: one real HTTP request through each server, repeated, median reported."""
import asyncio, socket, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from .parser import Node


async def _resolve_all(hosts, loop, timeout):
    out: dict = {}
    sem = asyncio.Semaphore(64)

    async def one(h):
        if h.replace(".", "").isdigit() or ":" in h:
            out[h] = h
            return
        async with sem:
            try:
                info = await asyncio.wait_for(loop.getaddrinfo(h, None, type=socket.SOCK_STREAM), timeout + 1)
                out[h] = info[0][4][0]
            except Exception:
                out[h] = None

    await asyncio.gather(*(one(h) for h in hosts))
    return out


async def _tcp_all(nodes, timeout, concurrency, retries, progress):
    loop = asyncio.get_running_loop()
    eps: dict = {}
    for n in nodes:
        if not n.udp:
            eps.setdefault((n.server, n.port), []).append(n.id)
    ips = await _resolve_all({h for h, _ in eps}, loop, timeout)
    sem = asyncio.Semaphore(concurrency)
    results: dict = {n.id: -1 for n in nodes if n.udp}       # UDP protocols can't be TCP-tested
    done = 0

    async def one(ep, ids):
        nonlocal done
        ip = ips.get(ep[0])
        best = None
        if ip:
            async with sem:
                for _ in range(1 + max(0, retries)):          # a retry avoids false "dead" verdicts
                    t = time.perf_counter()
                    try:
                        _, w = await asyncio.wait_for(asyncio.open_connection(ip, ep[1]), timeout)
                        best = max(1, int((time.perf_counter() - t) * 1000))
                        w.close()
                        break
                    except Exception:
                        continue
        for i in ids:
            results[i] = best
            done += 1
            if progress:
                progress(i, best, done, len(nodes))

    await asyncio.gather(*(one(ep, ids) for ep, ids in eps.items()))
    return results


def tcp_ping(nodes: list[Node], timeout=2.0, concurrency=400, retries=1, progress=None) -> dict:
    return asyncio.run(_tcp_all(nodes, timeout, concurrency, retries, progress))


def real_delay(api: str, secret: str, tags: list[str], url: str, timeout=4.0, workers=64,
               progress=None, group: str | None = None, rounds: int = 3, stats: dict | None = None) -> dict:
    """Latency of a real HTTP request *through* each server (what the user actually feels).

    Every server is tested `rounds` times (rounds 2+ only for servers that answered). The reported value is the
    MEDIAN, not the best sample, so a lucky packet can't make a mediocre server look fast. If `stats` is given it is
    filled with {tag: {"jitter": ms, "loss": 0..1}} so unstable servers can be ranked lower.
    (`group` is accepted for backward compatibility; per-server calls scale better than sing-box's batched group call.)"""
    import statistics
    from .core_runner import api_request
    total = len(tags)
    samples: dict = {t: [] for t in tags}
    attempts: dict = {t: 0 for t in tags}

    def one(tag):
        try:
            path = (f"/proxies/{urllib.parse.quote(tag, safe='')}/delay?"
                    f"url={urllib.parse.quote(url, safe='')}&timeout={int(timeout * 1000)}")
            d = api_request(api, secret, "GET", path, timeout=timeout + 2)
            return tag, int(d.get("delay") or 0) or None
        except Exception:
            return tag, None

    todo = list(tags)
    for r in range(max(1, rounds)):
        if not todo:
            break
        done = 0
        with ThreadPoolExecutor(max(1, min(workers, len(todo)))) as ex:
            for f in as_completed([ex.submit(one, t) for t in todo]):
                tag, v = f.result()
                attempts[tag] += 1
                if v:
                    samples[tag].append(v)
                done += 1
                if progress and r == 0:
                    progress(tag, v, done, total)             # live: first-round value
        todo = [t for t in todo if samples[t]]
    best: dict = {}
    for t in tags:
        v = samples[t]
        best[t] = int(statistics.median(v)) if v else None
        if stats is not None:
            stats[t] = {"jitter": int(statistics.pstdev(v)) if len(v) > 1 else 0,
                        "loss": round(1 - len(v) / attempts[t], 2) if attempts[t] else 1.0}
    if progress and rounds > 1:
        for i, t in enumerate(tags):
            progress(t, best[t], i + 1, total)                 # final: median
    return best
