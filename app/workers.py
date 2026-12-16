from PySide6.QtCore import QThread, Signal


class Task(QThread):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, fn, *a, with_progress=False, **kw):
        super().__init__()
        self.fn, self.a, self.kw, self.wp = fn, a, kw, with_progress

    def run(self):
        try:
            if self.wp:
                self.kw["progress"] = lambda *x: self.progress.emit(x)
            self.done.emit(self.fn(*self.a, **self.kw))
        except Exception as e:
            self.failed.emit(str(e))


class StatsPoller(QThread):
    """Live speed from sing-box's streaming /traffic endpoint (one tiny line per second) — far lighter than
    polling /connections, which gets huge when many connections are open."""
    tick = Signal(float, float, int, int, str)   # up/s, down/s, up_total, down_total, current

    def __init__(self, core):
        super().__init__()
        self.core, self._stop = core, False
        self.api, self.secret = core.api, core.secret

    def stop(self):
        self._stop = True

    def _now(self):
        from .core_runner import api_request
        try:
            sel = api_request(self.api, self.secret, "GET", "/proxies/proxy", timeout=2).get("now", "")
            if sel == "auto":
                sel = api_request(self.api, self.secret, "GET", "/proxies/auto", timeout=2).get("now", "")
            return sel
        except Exception:
            return ""

    def run(self):
        import json, urllib.request
        tu = td = n = 0
        now = ""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while not self._stop and self.core.running:
            try:
                req = urllib.request.Request(self.api + "/traffic", headers={"Authorization": f"Bearer {self.secret}"})
                with opener.open(req, timeout=2) as r:
                    for line in r:
                        if self._stop or not self.core.running:
                            return
                        d = json.loads(line)
                        up, down = int(d.get("up", 0)), int(d.get("down", 0))
                        tu += up; td += down
                        if n % 5 == 0:
                            now = self._now()
                        n += 1
                        self.tick.emit(up, down, tu, td, now)
            except Exception:
                self.msleep(1000)
