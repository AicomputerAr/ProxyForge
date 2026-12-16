import os, sys, ctypes, socket, json, io, zipfile, urllib.request
from pathlib import Path

APP_NAME = "ProxyForge"
VERSION = "1.0.0"
UA = "ProxyForge/1.0 sing-box"


def data_dir() -> Path:
    p = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def default_core_path() -> str:
    return str(exe_dir() / "core" / "sing-box.exe")


def own_process_name() -> str:
    return os.path.basename(sys.executable).lower()


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    if getattr(sys, "frozen", False):
        args = " ".join(f'"{a}"' for a in sys.argv[1:])
    else:
        args = " ".join(f'"{a}"' for a in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, None, 1)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def human_bytes(n) -> str:
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.2f} {u}"
        n /= 1024


def http_get(url: str, timeout=20, proxy: str | None = None, ua: str | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": ua or UA})
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {})
    )
    return opener.open(req, timeout=timeout)


def download_core(dest: str, log=print) -> str:
    """Download latest sing-box for windows-amd64 from GitHub and extract sing-box.exe."""
    log("Querying latest sing-box release...")
    with http_get("https://api.github.com/repos/SagerNet/sing-box/releases/latest") as r:
        rel = json.loads(r.read())
    asset = next(a for a in rel["assets"] if a["name"].endswith("windows-amd64.zip"))
    log(f"Downloading {asset['name']} ...")
    with http_get(asset["browser_download_url"], timeout=120) as r:
        blob = r.read()
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        member = next(n for n in z.namelist() if n.endswith("sing-box.exe"))
        Path(dest).write_bytes(z.read(member))
    return rel.get("tag_name", "")


def asset_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    return base / "assets" / name


def set_dark_titlebar(hwnd: int, dark: bool = True):
    """Windows 10/11: dark native title bar (no-op elsewhere)."""
    try:
        v = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(int(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


def set_autostart(enable: bool, minimized: bool = True):
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                             winreg.KEY_SET_VALUE)
        if enable:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}"'
            else:
                cmd = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}"'
            if minimized:
                cmd += " --minimized"
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


def fmt_duration(sec: float) -> str:
    sec = int(sec)
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def parse_interval_sec(s: str, default=180) -> int:
    """'3m' / '30s' / '1h' -> seconds."""
    try:
        s = s.strip().lower()
        mult = {"s": 1, "m": 60, "h": 3600}.get(s[-1], None)
        return int(float(s[:-1] if mult else s) * (mult or 1))
    except Exception:
        return default
