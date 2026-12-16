"""Per-service test: how well does each server work for Telegram / YouTube / Instagram …?

For every (server, service) we measure
  * ping : median time-to-first-byte of real requests through the server (sing-box delay API, 3 samples)
  * load : time to download the service's front page through the server (up to 1.5 MB) — what the user feels."""
import statistics, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from .core_runner import api_request
from .speed import node_ports, chunks, _opener
from .utils import UA

# key: (ping URL, page URL)
SERVICES = {
    "telegram": ("https://web.telegram.org/", "https://web.telegram.org/"),
    "youtube": ("https://www.youtube.com/generate_204", "https://www.youtube.com/"),
    "instagram": ("https://www.instagram.com/", "https://www.instagram.com/"),
    "whatsapp": ("https://web.whatsapp.com/", "https://web.whatsapp.com/"),
    "chatgpt": ("https://chatgpt.com/", "https://chatgpt.com/"),
}
PAGE_CAP = 1_500_000


def _ping(api, secret, tag, url, rounds=3, timeout=6.0):
    vals = []
    for _ in range(rounds):
        try:
            d = api_request(api, secret, "GET", f"/proxies/{urllib.parse.quote(tag, safe='')}/delay?"
                            f"url={urllib.parse.quote(url, safe='')}&timeout={int(timeout * 1000)}", timeout=timeout + 2)
            if d.get("delay"):
                vals.append(int(d["delay"]))
        except Exception:
            pass
    return int(statistics.median(vals)) if vals else None


def _load(port, url, cancel):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 " + UA, "Accept-Language": "en"})
    t0, got = time.perf_counter(), 0
    try:
        with _opener(port).open(req, timeout=14) as r:
            while got < PAGE_CAP and not cancel():
                c = r.read(65536)
                if not c:
                    break
                got += len(c)
    except Exception:
        if got < 20_000:
            return None
    return int((time.perf_counter() - t0) * 1000) if got >= 1_000 else None


def svc_score(r) -> float | None:
    """Lower is better. Page-load time is what matters most; ping breaks ties."""
    if not r or (r.get("ms") is None and r.get("load") is None):
        return None
    return (r["load"] if r.get("load") else (r["ms"] or 0) * 4) + (r.get("ms") or 0)


def service_test(st, nodes, services, progress=None, cancel=lambda: False):
    """Returns {node_id: {service: {"ms","load"}}}. progress(nid, result, done, total)."""
    out: dict = {}
    total, done = len(nodes), [0]

    def one(n, ports, api, secret):
        res = {}
        for sv in services:
            if cancel():
                break
            pu, lu = SERVICES[sv]
            res[sv] = {"ms": _ping(api, secret, n.id, pu), "load": _load(ports[n.id], lu, cancel)}
        return n.id, res

    for chunk in chunks(nodes, 12):
        if cancel():
            break
        with node_ports(st, chunk) as (ports, api, secret, dropped):
            for d in dropped:
                out[d] = {sv: {"ms": None, "load": None} for sv in services}
            todo = [n for n in chunk if n.id not in dropped]
            with ThreadPoolExecutor(max(1, min(3, st.speed_parallel))) as ex:
                for nid, res in ex.map(lambda n: one(n, ports, api, secret), todo):
                    out[nid] = res
                    done[0] += 1
                    if progress:
                        progress(nid, res, done[0], total)
    return out
