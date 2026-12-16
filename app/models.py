import json, time, uuid, secrets
from dataclasses import dataclass, field, asdict, fields
from threading import RLock
from .utils import data_dir, default_core_path
from .parser import parse_link, Node


@dataclass
class Settings:
    # ---- app
    language: str = "fa"              # fa | en
    theme: str = "dark"               # dark | light
    start_with_windows: bool = False
    start_minimized: bool = True
    auto_connect: bool = False
    close_to_tray: bool = True        # X button hides to tray (False = quit)
    # ---- connection
    mode: str = "tun"                 # tun | system_proxy
    core_path: str = field(default_factory=default_core_path)
    mixed_port: int = 2080
    clash_port: int = 9090
    clash_secret: str = field(default_factory=lambda: secrets.token_hex(8))
    tun_stack: str = "mixed"
    tun_mtu: int = 9000
    strict_route: bool = True         # also acts like a kill-switch for leaks
    bypass_lan: bool = True
    allow_lan: bool = False
    ipv6: bool = False
    sniff: bool = True
    log_level: str = "warn"
    # ---- dns
    dns_remote: str = "https://1.1.1.1/dns-query"
    dns_direct: str = "8.8.8.8"
    dns_strategy: str = "ipv4_only"
    # ---- fragment / mux
    fragment: bool = False
    fragment_delay: str = "500ms"
    record_fragment: bool = False
    mux: bool = False
    mux_protocol: str = "h2mux"
    mux_max_conn: int = 4
    # ---- health
    health_policy: str = "hide"       # hide | delete | off
    health_threshold: int = 3
    # ---- ping
    ping_method: str = "both"         # tcp | real | both (TCP filter, then real delay through each server)
    ping_timeout: float = 2.0
    ping_retries: int = 1
    real_rounds: int = 3              # real-delay samples per server (median is reported)
    real_test_limit: int = 0          # in "both" mode: max TCP-alive servers to real-test (0 = all)
    speed_url: str = "https://speed.cloudflare.com/__down?bytes=50000000"
    speed_seconds: int = 6
    speed_max_mb: int = 30
    speed_top_n: int = 10
    speed_parallel: int = 3           # servers measured at the same time
    svc_top_n: int = 8                # service test: how many best servers to compare
    ping_concurrency: int = 400
    test_url: str = "https://www.gstatic.com/generate_204"
    ping_after_update: bool = True
    ping_on_start: bool = False
    ping_bg_minutes: int = 0          # 0 = off
    # ---- auto select
    auto_best: bool = True
    auto_interval: str = "3m"
    auto_tolerance: int = 50
    auto_top_n: int = 30
    # ---- subscriptions
    builtin_sub: bool = True          # auto-fetch the built-in public server list
    max_config_nodes: int = 200       # servers actually put in the running config (fastest first)
    sub_update_hours: int = 12        # 0 = off
    sub_user_agent: str = "ProxyForge/1.0 sing-box"
    # ---- routing
    default_action: str = "proxy"     # proxy | direct   (what unlisted apps/traffic do)
    apps: list = field(default_factory=list)          # [{"name":"chrome.exe","action":"direct|proxy|block"}]
    custom_rules: list = field(default_factory=list)  # [{"type":"domain_suffix","value":"x.com","action":"direct"}]
    selected: str = "auto"
    # ---- smart tune bookkeeping
    last_tune: dict = field(default_factory=dict)


class Store:
    def __init__(self):
        self.path = data_dir() / "data.json"
        self.lock = RLock()
        d = {}
        try:
            d = json.loads(self.path.read_text("utf-8"))
        except Exception:
            pass
        names = {f.name for f in fields(Settings)}
        self.settings = Settings(**{k: v for k, v in d.get("settings", {}).items() if k in names})
        self.subs: list[dict] = d.get("subs", [])
        self.health: dict[str, dict] = d.get("health", {})
        self._nodes: list[Node] | None = None

    # ---------- persistence
    def save(self):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"settings": asdict(self.settings), "subs": self.subs,
                                       "health": self.health}, ensure_ascii=False), "utf-8")
            tmp.replace(self.path)

    # ---------- nodes
    def nodes(self, include_hidden=True, include_disabled=False) -> list[Node]:
        with self.lock:
            if self._nodes is None:
                seen, out = set(), []
                for sub in self.subs:
                    for link in sub["links"]:
                        n = parse_link(link, sub["id"])
                        if n and n.id not in seen:
                            seen.add(n.id); out.append(n)
                self._nodes = out
            off = set() if include_disabled else {x["id"] for x in self.subs if not x.get("enabled", True)}
            return [n for n in self._nodes if n.sub_id not in off and (include_hidden or not self.h(n.id).get("hidden"))]

    def h(self, nid) -> dict:
        return self.health.get(nid, {})

    def sub_name(self, sub_id) -> str:
        return next((s["name"] for s in self.subs if s["id"] == sub_id), "?")

    # ---------- subscriptions
    def add_sub(self, name, url, data: dict, builtin=False) -> dict:
        sub = {"id": uuid.uuid4().hex[:8], "name": name or data.get("title") or "Subscription",
               "url": url, "links": data["links"], "usage": data.get("usage", {}),
               "updated": data.get("updated", int(time.time())), "health_policy": "inherit", "enabled": True,
               "builtin": builtin}
        with self.lock:
            self.subs.append(sub); self._nodes = None
        self.save()
        return sub

    def update_sub(self, sub_id, data: dict):
        with self.lock:
            sub = next(s for s in self.subs if s["id"] == sub_id)
            sub["links"], sub["usage"], sub["updated"] = data["links"], data.get("usage", {}), data["updated"]
            self._nodes = None
            alive = {n.id for n in self.nodes(include_disabled=True)}
            self.health = {k: v for k, v in self.health.items() if k in alive}
        self.save()

    def builtin(self):
        return next((x for x in self.subs if x.get("builtin")), None)

    def ensure_builtin(self, url):
        """Create the (empty) built-in subscription entry so the UI can show it while it downloads."""
        if self.builtin():
            return self.builtin()
        sub = {"id": "builtin", "name": "Public servers", "url": url, "links": [], "usage": {}, "updated": 0,
               "health_policy": "inherit", "enabled": True, "builtin": True}
        with self.lock:
            self.subs.insert(0, sub); self._nodes = None
        self.save()
        return sub

    def drop_builtin(self):
        with self.lock:
            self.subs = [x for x in self.subs if not x.get("builtin")]; self._nodes = None
            alive = {n.id for n in self.nodes(include_disabled=True)}
            self.health = {k: v for k, v in self.health.items() if k in alive}
        self.save()

    def set_sub_enabled(self, sub_id, on: bool):
        with self.lock:
            for x in self.subs:
                if x["id"] == sub_id: x["enabled"] = on
            self._nodes = None
        self.save()

    def solo_sub(self, sub_id):
        with self.lock:
            for x in self.subs: x["enabled"] = x["id"] == sub_id
            self._nodes = None
        self.save()

    def enable_all(self):
        with self.lock:
            for x in self.subs: x["enabled"] = True
            self._nodes = None
        self.save()

    def set_sub_policy(self, sub_id, policy):
        with self.lock:
            for s in self.subs:
                if s["id"] == sub_id:
                    s["health_policy"] = policy
        self.save()

    def remove_sub(self, sub_id):
        with self.lock:
            self.subs = [s for s in self.subs if s["id"] != sub_id]; self._nodes = None
        self.save()

    def delete_nodes(self, ids):
        ids = set(ids)
        with self.lock:
            dead = {n.link for n in self.nodes(include_disabled=True) if n.id in ids}
            for s in self.subs:
                s["links"] = [l for l in s["links"] if l not in dead]
            for i in ids:
                self.health.pop(i, None)
            self._nodes = None
        self.save()

    # ---------- health policy
    def sub_policy(self, sub_id) -> str:
        p = next((s.get("health_policy", "inherit") for s in self.subs if s["id"] == sub_id), "inherit")
        return self.settings.health_policy if p in ("inherit", None, "") else p

    def apply_results(self, results: dict) -> tuple[int, int]:
        """results: id -> {"tcp": ms|None|-1, "real": ms|None}; a key is absent when that stage did not run.
        A server counts as failed if TCP failed OR the real request through it failed.
        Returns (hidden, deleted)."""
        st, hidden, to_delete = self.settings, 0, []
        sub_of = {n.id: n.sub_id for n in self.nodes(include_disabled=True)}
        with self.lock:
            for nid, r in results.items():
                if nid not in sub_of:
                    continue
                h = self.health.setdefault(nid, {"fails": 0, "hidden": False, "ping": None})
                tcp, has_tcp = r.get("tcp"), "tcp" in r
                has_real = "real" in r
                failed = (has_tcp and tcp is None) or (has_real and r["real"] is None)
                if has_tcp and tcp is None:
                    h["real"] = None
                if failed:
                    h["fails"] += 1
                    if has_tcp: h["ping"] = None
                    if has_real: h["real"] = None
                    pol = self.sub_policy(sub_of[nid])
                    if pol != "off" and h["fails"] >= st.health_threshold:
                        if pol == "delete":
                            to_delete.append(nid)
                        elif not h["hidden"]:
                            h["hidden"] = True; hidden += 1
                else:
                    h.update(fails=0, hidden=False)
                    if has_tcp and tcp != -1: h["ping"] = tcp
                    if has_real:
                        h["real"] = r["real"]
                        for k in ("jitter", "loss"):
                            if k in r: h[k] = r[k]
        if to_delete:
            self.delete_nodes(to_delete)
        self.save()
        return hidden, len(to_delete)

    # ---------- ranking: real delay (through the server) beats plain TCP connect time
    def score(self, nid):
        h = self.h(nid); r, p = h.get("real"), h.get("ping")
        if r and r > 0:
            sp = h.get("speed")                       # a "fast ping" server that crawls on downloads must not win
            slow = 2000 if sp and sp < 3 else 600 if sp and sp < 8 else 0
            return r + 1.5 * (h.get("jitter") or 0) + 400 * (h.get("loss") or 0) + slow   # unstable servers rank lower
        if p and p > 0: return p + 10000          # never verified through the proxy -> ranked after verified ones
        return None

    def best_ms(self, nid):
        h = self.h(nid)
        return h.get("real") or (h.get("ping") if (h.get("ping") or 0) > 0 else None)

    def set_speed(self, nid, mbps):
        with self.lock:
            self.health.setdefault(nid, {"fails": 0, "hidden": False, "ping": None})["speed"] = mbps
        self.save()

    def mark_invalid(self, ids):
        with self.lock:
            for i in ids:
                h = self.health.setdefault(i, {"fails": 0, "hidden": False, "ping": None})
                h.update(hidden=True, invalid=True, ping=None, real=None)
        self.save()

    def set_svc(self, nid, res: dict):
        with self.lock:
            self.health.setdefault(nid, {"fails": 0, "hidden": False, "ping": None}).setdefault("svc", {}).update(res)
        self.save()

    def unhide_all(self):
        with self.lock:
            for h in self.health.values():
                h["hidden"] = False; h["fails"] = 0; h.pop("invalid", None)
        self.save()

    def best_nodes(self, n=1):
        scored = sorted((self.score(x.id), x.id) for x in self.nodes(False) if self.score(x.id) is not None)
        return [i for _, i in scored[:n]]
