import json, os, re, subprocess, threading, time, urllib.request, weakref
from .utils import data_dir

NOWIN = 0x08000000


class CoreError(Exception):
    pass


def api_request(base, secret, method, path, body=None, timeout=3):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


_job = None


def _bind_to_job(proc):
    """Windows: put sing-box in a kill-on-close job object so it can NEVER outlive ProxyForge (End Task, crash…),
    otherwise an orphaned core keeps the TUN adapter / system proxy and the internet looks 'stuck'."""
    global _job
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes as wt
        k = ctypes.windll.kernel32
        class BASIC(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wt.DWORD), ("c", ctypes.c_size_t),
                        ("d", ctypes.c_size_t), ("e", wt.DWORD), ("f", ctypes.c_size_t), ("g", wt.DWORD), ("h", wt.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in "abcdef"]
        class EXT(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IO), ("p", ctypes.c_size_t), ("j", ctypes.c_size_t),
                        ("pk", ctypes.c_size_t), ("pj", ctypes.c_size_t)]
        if _job is None:
            k.CreateJobObjectW.restype = wt.HANDLE
            h = k.CreateJobObjectW(None, None)
            info = EXT(); info.Basic.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info))
            _job = h
        k.AssignProcessToJobObject(_job, wt.HANDLE(int(proc._handle)))
    except Exception:
        pass


class Core:
    _all: "weakref.WeakSet" = weakref.WeakSet()

    @classmethod
    def kill_all(cls):
        for c in list(cls._all):
            p = c.proc
            if p and p.poll() is None:
                try:
                    p.kill()
                except Exception:
                    pass

    def __init__(self, log_cb=None, name="config.json"):
        Core._all.add(self)
        self.proc = None
        self.log_cb = log_cb or (lambda s: None)
        self.api = ""
        self.secret = ""
        self.name = name

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, core_path, cfg: dict, api_port: int, secret: str):
        if not os.path.isfile(core_path):
            raise CoreError(f"sing-box not found at:\n{core_path}")
        cfgp = data_dir() / self.name
        cfgp.write_text(json.dumps(cfg, indent=1), "utf-8")
        chk = subprocess.run([core_path, "check", "-c", str(cfgp)], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", creationflags=NOWIN, cwd=data_dir())
        if chk.returncode:
            raise CoreError("Config check failed:\n" + (chk.stdout + chk.stderr).strip())
        self.proc = subprocess.Popen([core_path, "run", "-c", str(cfgp), "-D", str(data_dir())],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", creationflags=NOWIN, cwd=data_dir())
        _bind_to_job(self.proc)
        threading.Thread(target=self._pump, daemon=True).start()
        self.api, self.secret = f"http://127.0.0.1:{api_port}", secret
        for _ in range(80):
            if self.proc.poll() is not None:
                raise CoreError("sing-box exited right after start (see Logs tab).")
            try:
                api_request(self.api, secret, "GET", "/version", timeout=1)
                return
            except Exception:
                time.sleep(0.1)
        self.stop()
        raise CoreError("sing-box did not become ready in time.")

    def _pump(self):
        p = self.proc
        for line in p.stdout:
            self.log_cb(line.rstrip())

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()


def _drop_outbound(cfg: dict, tag: str):
    cfg["outbounds"] = [o for o in cfg["outbounds"] if o.get("tag") != tag]
    for o in cfg["outbounds"]:
        if isinstance(o.get("outbounds"), list) and tag in o["outbounds"]:
            o["outbounds"] = [t for t in o["outbounds"] if t != tag]
            if not o["outbounds"] and o.get("type") in ("selector", "urltest"):
                raise CoreError("No valid servers left after removing invalid ones.")
    r = cfg.get("route", {})
    r["rules"] = [x for x in r.get("rules", []) if x.get("outbound") != tag]


def start_pruned(core: "Core", core_path, cfg: dict, api_port: int, secret: str, max_drop=300) -> list[str]:
    """Start the core. If sing-box rejects a single server ("initialize outbound[56]: unknown method"), that server is
    removed from the config and the start is retried, so one broken entry can never block everyone else.
    Returns the tags that had to be dropped."""
    dropped: list[str] = []
    for _ in range(max_drop + 1):
        try:
            core.start(core_path, cfg, api_port, secret)
            return dropped
        except CoreError as e:
            m = re.search(r"outbounds?\[(\d+)\]", str(e))
            obs = cfg.get("outbounds", [])
            if not m or int(m.group(1)) >= len(obs):
                raise
            ob = obs[int(m.group(1))]
            if ob.get("type") in ("direct", "block", "dns", "selector", "urltest") or not ob.get("tag"):
                raise
            dropped.append(ob["tag"])
            _drop_outbound(cfg, ob["tag"])
    raise CoreError("Too many invalid servers in the list.")


# ---------------- Windows system proxy
def set_system_proxy(enable: bool, port: int = 0):
    import winreg, ctypes
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Internet Settings", 0, winreg.KEY_SET_VALUE)
    winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1 if enable else 0)
    if enable:
        winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"127.0.0.1:{port}")
        winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, "localhost;127.*;10.*;172.16.*;192.168.*;<local>")
    winreg.CloseKey(key)
    wininet = ctypes.windll.wininet
    wininet.InternetSetOptionW(0, 39, 0, 0)  # SETTINGS_CHANGED
    wininet.InternetSetOptionW(0, 37, 0, 0)  # REFRESH
