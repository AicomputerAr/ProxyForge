import re, time
from .parser import extract_links
from .utils import http_get


def parse_userinfo(h: str | None) -> dict:
    out = {}
    for k, v in re.findall(r"(\w+)=(\d+)", h or ""):
        out[k] = int(v)
    return out


BUILTIN_URL = "https://raw.githubusercontent.com/barry-far/V2ray-config/main/All_Configs_base64_Sub.txt"
BUILTIN_MIRRORS = ["https://cdn.jsdelivr.net/gh/barry-far/V2ray-config@main/All_Configs_base64_Sub.txt"]


def fetch_with_fallback(url: str, proxy=None, ua=None, mirrors=()) -> dict:
    last = None
    for u in (url, *mirrors):
        for px in ((proxy,) if proxy else (None,)):
            try:
                return fetch_subscription(u, px, ua)
            except Exception as e:
                last = e
    raise last


def fetch_subscription(url: str, proxy: str | None = None, ua: str | None = None) -> dict:
    with http_get(url, timeout=40, proxy=proxy, ua=ua) as r:
        body = r.read().decode("utf-8", "ignore")
        info = parse_userinfo(r.headers.get("subscription-userinfo"))
        title = r.headers.get("profile-title", "")
        interval = r.headers.get("profile-update-interval")
    links = extract_links(body)
    if not links:
        raise ValueError("No supported links found (Clash/YAML is not supported yet)")
    return {"links": links, "usage": info, "title": title, "interval": interval, "updated": int(time.time())}


def read_config_file(path: str) -> dict:
    """Import .npv / .npv4 / .txt / .json files (plain text, base64, share-links, Xray or sing-box JSON)."""
    raw = open(path, "rb").read()
    if raw[:4] == b"NPVS":                       # NapsternetV encrypted container
        raise ValueError("NPVS_ENCRYPTED")
    text = raw.decode("utf-8", "ignore")
    links = extract_links(text)
    if not links:
        raise ValueError("ENCRYPTED_OR_UNKNOWN")
    return {"links": links, "usage": {}, "updated": int(time.time())}
