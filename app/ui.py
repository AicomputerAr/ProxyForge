import os, sys, time, threading, dataclasses
from PySide6.QtCore import Qt, QObject, Signal, QTimer
from PySide6.QtGui import QFontDatabase, QFont, QAction, QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QMenu,
                               QSystemTrayIcon, QMessageBox, QFrame)
from . import i18n, theme, logo
from .i18n import tr, digits
from .models import Store
from .core_runner import Core, CoreError, api_request, set_system_proxy, start_pruned
from .config_builder import build_config, build_test_config
from .subscription import fetch_subscription, fetch_with_fallback, read_config_file, BUILTIN_URL, BUILTIN_MIRRORS
from .pinger import tcp_ping, real_delay
from .speed import speed_test, estimate_seconds
from .workers import Task, StatsPoller
from .utils import (is_admin, relaunch_as_admin, free_port, download_core, asset_path, set_dark_titlebar,
                    set_autostart, VERSION, human_bytes)
from .widgets import NavBar, FadeStack, Toast, label, card, page_header, clear_icon_cache, ibtn
from .pages.home import HomePage
from .pages.servers import ServersPage
from .pages.subs import SubsPage
from .pages.routing import RoutingPage
from .pages.smart_page import SmartPage
from .pages.settings import SettingsPage
from .pages.logs import LogsPage

NAV = [("home", "home", "nav.home"), ("servers", "server", "nav.servers"), ("subs", "sub", "nav.subs"),
       ("routing", "shield", "nav.routing"), ("smart", "wand", "nav.smart"), ("settings", "sliders", "nav.settings"),
       ("logs", "logs", "nav.logs"), ("about", "info", "nav.about")]
# settings whose change requires restarting a live connection
RESTART_KEYS = {"mode", "mixed_port", "clash_port", "tun_stack", "tun_mtu", "strict_route", "bypass_lan", "allow_lan", "ipv6",
                "sniff", "log_level", "dns_remote", "dns_direct", "dns_strategy", "fragment", "fragment_delay",
                "record_fragment", "mux", "mux_protocol", "mux_max_conn", "auto_best", "auto_interval", "auto_tolerance",
                "auto_top_n", "test_url", "default_action"}


def load_fonts():
    for f in ("Vazirmatn-Regular.ttf", "Vazirmatn-Medium.ttf", "Vazirmatn-Bold.ttf"):
        p = asset_path("fonts/" + f)
        if p.exists():
            QFontDatabase.addApplicationFont(str(p))
    QApplication.setFont(QFont(theme.FONT, 10))


class Bridge(QObject):
    log = Signal(str)


class AboutPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.addWidget(page_header(tr("nav.about")))
        c = card(); l = QVBoxLayout(c); l.setContentsMargins(30, 28, 30, 28); l.setSpacing(8); l.setAlignment(Qt.AlignHCenter)
        pic = QLabel(); pic.setPixmap(logo.pixmap(112)); pic.setAlignment(Qt.AlignCenter); l.addWidget(pic)
        n = label(tr("app.name"), "h1"); n.setAlignment(Qt.AlignCenter); l.addWidget(n)
        t = label(tr("ab.text"), "muted"); t.setAlignment(Qt.AlignCenter); l.addWidget(t)
        core = win.store.settings.core_path
        c2 = label(f"v{VERSION} · {tr('ab.core')}: sing-box " + ("✓" if os.path.isfile(core) else tr("ab.notfound")), "faint")
        c2.setAlignment(Qt.AlignCenter); l.addWidget(c2)
        v.addWidget(c); v.addStretch(1)


class MainWindow(QMainWindow):
    def __init__(self, start_minimized=False):
        super().__init__()
        self.store = Store()
        self.bridge = Bridge()
        self.core = Core(log_cb=self.bridge.log.emit)
        self.poller = None
        self._old_pollers = []
        self.tasks: list[Task] = []
        self.testing = False
        self.speeding = False
        self._speed_cancel = False
        self._reconnect_after = False
        self.cfg_ids: set = set()
        self._test_auto = False
        self._stopper = None
        self._rstats: dict = {}
        self.t0 = 0.0
        self.state = "off"
        self.last_now = ""
        self.pages: dict = {}
        self._reconnecting = False
        self._after_connect = None
        i18n.set_lang(self.store.settings.language)
        self._apply_look()
        self.setWindowTitle("ProxyForge")
        self.setWindowIcon(logo.app_icon())
        self.resize(1180, 740); self.setMinimumSize(980, 640)
        self._build()
        # tray
        self.tray = QSystemTrayIcon(logo.tray_icon("off"), self)
        self.tray.activated.connect(lambda r: self.showNormal() if r == QSystemTrayIcon.Trigger else None)
        self._tray_menu(); self.tray.show()
        # background timers
        self.sub_timer = QTimer(self, interval=10 * 60 * 1000); self.sub_timer.timeout.connect(self._auto_update_subs); self.sub_timer.start()
        self.ping_timer = QTimer(self); self.ping_timer.timeout.connect(self._bg_ping); self._arm_ping_timer()
        QTimer.singleShot(0, lambda: set_dark_titlebar(self.winId(), theme.NAME == "dark"))
        QTimer.singleShot(300, self.sync_builtin)
        if self.store.settings.ping_on_start and self.store.nodes():
            QTimer.singleShot(800, lambda: self.test_all(auto=True))
        if self.store.settings.auto_connect:
            QTimer.singleShot(1200, self.vpn_on)
        if not os.path.isfile(self.store.settings.core_path):
            QTimer.singleShot(600, lambda: self.toast(tr("msg.nocore"), "warn", 6000))
        self.start_minimized = start_minimized

    # ------------------------------------------------------------------ look & build
    def _apply_look(self):
        QApplication.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        theme.apply(QApplication.instance(), self.store.settings.theme)
        clear_icon_cache()

    def _build(self, goto="home"):
        root = QWidget(); root.setObjectName("root")
        root.setStyleSheet(f"QWidget#root{{background:{theme.PAL['bg']};}}")
        h = QHBoxLayout(root); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        self.nav = NavBar()
        head = QWidget(); hl = QHBoxLayout(head); hl.setContentsMargins(8, 8, 8, 18); hl.setSpacing(10)
        pic = QLabel(); pic.setPixmap(logo.pixmap(40)); hl.addWidget(pic)
        col = QVBoxLayout(); col.setSpacing(0)
        col.addWidget(label(tr("app.name"), "h2")); col.addWidget(label(tr("app.tag"), "faint")); hl.addLayout(col, 1)
        self.nav.header(head)
        for key, ico, tk in NAV:
            self.nav.add(key, ico, tk)
        self.nav.finish()
        self.nav._lay.addWidget(label(f"v{VERSION}", "faint"))
        self.stack = FadeStack()
        self.home, self.servers, self.subs = HomePage(self), ServersPage(self), SubsPage(self)
        self.routing, self.smart, self.settings = RoutingPage(self), SmartPage(self), SettingsPage(self)
        self.logs, self.about = LogsPage(self), AboutPage(self)
        self.pages = dict(home=self.home, servers=self.servers, subs=self.subs, routing=self.routing, smart=self.smart,
                          settings=self.settings, logs=self.logs, about=self.about)
        for k, _, _ in NAV:
            self.stack.addWidget(self.pages[k])
        try:
            self.bridge.log.disconnect()
        except Exception:
            pass
        self.bridge.log.connect(self.logs.add)
        self.nav.changed.connect(self.stack.setCurrentIndex)
        h.addWidget(self.nav); h.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.nav.retheme()
        self.nav.select([k for k, _, _ in NAV].index(goto), emit=False); self.stack.setCurrentIndex(self.nav.cur)
        self.refresh_all()
        self.home.set_state(self.state)
        if self.state == "off":
            pass

    def goto(self, key):
        i = [k for k, _, _ in NAV].index(key)
        self.nav.select(i)

    def toast(self, text, kind="info", ms=2800):
        Toast.show(self.centralWidget(), text, kind, ms)

    def _tray_menu(self):
        m = QMenu()
        m.addAction(tr("tray.show"), self.showNormal); m.addAction(tr("tray.toggle"), self.toggle)
        m.addSeparator(); m.addAction(tr("tray.quit"), self.quit_app)
        self.tray.setContextMenu(m); self._tray_m = m

    # ------------------------------------------------------------------ helpers
    def run(self, fn, *a, on_done=None, progress=None, on_fail=None, **kw):
        t = Task(fn, *a, with_progress=progress is not None, **kw)
        if on_done: t.done.connect(on_done)
        if progress: t.progress.connect(progress)
        t.failed.connect(on_fail or (lambda e: (self.toast(e, "bad", 5000), self.bridge.log.emit("ERR " + e))))
        t.finished.connect(lambda: self.tasks.remove(t) if t in self.tasks else None)
        self.tasks.append(t); t.start()
        return t

    def refresh_all(self):
        self.servers.refresh(); self.subs.refresh(); self.home.refresh()
        self.smart.refresh()

    def node_name(self, nid):
        return next((n.name for n in self.store.nodes() if n.id == nid), nid if nid != "auto" else tr("home.auto"))

    def routing_changed(self):
        if self.core.running:
            self.toast(tr("rt.reconnect"), "warn")

    # ------------------------------------------------------------------ settings
    def apply_settings(self, d: dict):
        st = self.store.settings
        before = dataclasses.asdict(st)
        for k, v in d.items():
            setattr(st, k, v)
        self.store.save()
        changed = {k for k in d if before.get(k) != d[k]}
        set_autostart(st.start_with_windows, st.start_minimized)
        if "builtin_sub" in changed:
            self.sync_builtin(force=True)
        self._arm_ping_timer()
        if changed & {"language", "theme"}:
            i18n.set_lang(st.language); self._apply_look()
            self._build("settings"); self._tray_menu()
            QTimer.singleShot(0, lambda: set_dark_titlebar(self.winId(), theme.NAME == "dark"))
        self.toast(tr("st.saved"), "ok")
        if self.core.running and changed & RESTART_KEYS:
            self.toast(tr("msg.reconnect"), "info"); self.reconnect()

    def apply_tune(self, d):
        merged = dataclasses.asdict(self.store.settings)
        merged.update(d)
        for k, v in d.items():
            setattr(self.store.settings, k, v)
        self.store.save(); self.settings.load()
        if self.core.running and set(d) & RESTART_KEYS:
            self.reconnect()

    def smart_prepare(self, then):
        """Smart tune needs a clean (disconnected) network for honest measurements."""
        if self.core.running:
            self.vpn_off()
            self._after_tune_reconnect = True
        QTimer.singleShot(400, then)

    def get_core(self):
        self.toast(tr("msg.dlcore"))
        self.run(download_core, self.store.settings.core_path, on_done=lambda tag: (self.toast(tr("msg.coreok", tag), "ok"), self.smart.refresh()))

    # ------------------------------------------------------------------ subscriptions
    def add_sub_url(self, url, name):
        self.toast(tr("sub.fetching"))
        def done(data):
            sub = self.store.add_sub(name, url, data)
            self.toast(tr("sub.added", sub["name"], digits(len(data["links"]))), "ok")
            self.refresh_all()
            if self.store.settings.ping_after_update: self.test_all(auto=True)
        self.run(fetch_subscription, url, None, self.store.settings.sub_user_agent, on_done=done)

    # ---- built-in public list
    def sync_builtin(self, force=False):
        st = self.store.settings
        if not st.builtin_sub:
            if self.store.builtin():
                self.store.drop_builtin(); self.refresh_all()
            return
        sub = self.store.ensure_builtin(BUILTIN_URL)
        stale = time.time() - sub.get("updated", 0) > max(1, st.sub_update_hours or 12) * 3600
        if force or not sub["links"] or stale:
            self.toast(tr("sub.downloading"))
            self.update_subs(["builtin"], first=not sub["links"])
        self.refresh_all()

    def subs_activity_changed(self):
        self.refresh_all()
        if self.core.running: self.toast(tr("sub.reconnect"), "warn")

    def import_files(self, paths):
        for pth in paths:
            name = os.path.basename(pth)
            def done(data, name=name):
                self.store.add_sub(name, "", data); self.refresh_all()
                self.toast(tr("sub.imported", digits(len(data["links"])), name), "ok")
            self.run(read_config_file, pth, on_done=done,
                     on_fail=lambda e: self.toast(tr("sub.import_npvs") if "NPVS" in e else tr("sub.import_fail") if "ENCRYPTED" in e else e, "bad", 8000))

    def update_all(self):
        self.update_subs([s["id"] for s in self.store.subs if s["url"]])

    def update_subs(self, ids, first=False):
        proxy = f"http://127.0.0.1:{self.store.settings.mixed_port}" if self.core.running else None
        for sid in ids:
            sub = next((s for s in self.store.subs if s["id"] == sid), None)
            if not sub or not sub["url"]: continue
            def done(data, sid=sid):
                self.store.update_sub(sid, data); self.refresh_all()
                self.toast(tr("sub.updated_ok", digits(len(data["links"]))), "ok")
                if self.store.settings.ping_after_update: self.test_all(auto=True)
            mirrors = BUILTIN_MIRRORS if sub.get("builtin") else ()
            fail = (lambda e: self.toast(tr("sub.builtin_fail"), "bad", 5000)) if sub.get("builtin") else None
            self.run(fetch_with_fallback, sub["url"], proxy, self.store.settings.sub_user_agent, mirrors,
                     on_done=done, on_fail=fail)

    def _auto_update_subs(self):
        h = self.store.settings.sub_update_hours
        if h <= 0: return
        due = [s["id"] for s in self.store.subs if s.get("url") and time.time() - s.get("updated", 0) > h * 3600]
        if due: self.update_subs(due)

    def _arm_ping_timer(self):
        m = self.store.settings.ping_bg_minutes
        self.ping_timer.stop()
        if m > 0: self.ping_timer.start(m * 60 * 1000)

    def _bg_ping(self):
        if not self.testing: self.test_all(auto=True)

    # ------------------------------------------------------------------ testing
    def test_all(self, auto=False):
        self.test_ids([n.id for n in self.store.nodes()], auto=auto)

    def with_disconnect(self, fn, msg_key):
        """Tests that spawn their own sing-box would be routed through a live TUN: disconnect first, reconnect after."""
        if self.core.running:
            self.toast(tr(msg_key), "info", 4000)
            self.vpn_off(); self._reconnect_after = True
            QTimer.singleShot(600, fn)
        else:
            fn()

    def _job_end(self):
        if self._reconnect_after:
            self._reconnect_after = False; QTimer.singleShot(300, self.vpn_on)

    def test_ids(self, ids, auto=False):
        """auto=True: background test (after update / on start / periodic). It must NEVER disturb the user:
        TCP only, gentle concurrency, no core spawned and no disconnect."""
        if self.testing or self.speeding: return
        st = self.store.settings
        ids = set(ids)
        nodes = [n for n in self.store.nodes() if n.id in ids]
        if not nodes: return
        mode = "tcp" if auto else st.ping_method
        if mode != "tcp" and not os.path.isfile(st.core_path):
            self.toast(tr("srv.real.needcore"), "warn", 5000); mode = "tcp"
        light = self.core.running                      # connected: keep the test gentle so the user's traffic isn't starved
        need_full = mode != "tcp" and light and any(n.id not in self.cfg_ids for n in nodes)
        if need_full:
            box = QMessageBox(self); box.setWindowTitle(tr("srv.testall")); box.setText(tr("srv.test.live"))
            b_full = box.addButton(tr("srv.test.live.full"), QMessageBox.AcceptRole)
            b_live = box.addButton(tr("srv.test.live.keep"), QMessageBox.ActionRole)
            box.addButton(tr("common.cancel"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_live:
                need_full = False
            elif box.clickedButton() is not b_full:
                return
        self._test_auto = auto
        self.testing = True
        self.servers.test_started()

        def prog(x):
            stage, nid, ms, done, total = x
            m = self.servers.model
            (m.live_tcp if stage == "tcp" else m.live_real)[nid] = ms
            self.servers.test_progress(stage, done, total)

        def go():
            self.run(self._do_tests, nodes, mode, light and not need_full, on_done=self.tests_done, progress=prog, on_fail=self._test_failed)
        if need_full:
            self.with_disconnect(go, "srv.disc.test")      # the live core only knows the fastest servers
        else:
            go()

    def _do_tests(self, nodes, mode, light=False, progress=None):
        """Stage 1: TCP connect (very fast filter). Stage 2: real HTTP request *through* each alive server."""
        st = self.store.settings
        out = {n.id: {} for n in nodes}
        emit = lambda stage: (lambda nid, ms, done, total: progress(stage, nid, ms, done, total))
        if mode in ("tcp", "both"):
            for k, v in tcp_ping(nodes, st.ping_timeout, min(st.ping_concurrency, 150 if light else 400), st.ping_retries, progress=emit("tcp")).items():
                out[k]["tcp"] = v
        if mode == "tcp":
            return out
        by = {n.id: n for n in nodes}
        if mode == "both":
            alive = sorted((out[i]["tcp"], i) for i in out if (out[i].get("tcp") or 0) > 0)
            lim = st.real_test_limit or None                   # 0 = test every alive server
            cand = [by[i] for _, i in alive[:lim]]
            cand += [by[i] for i in out if out[i].get("tcp") == -1][:lim]      # UDP protocols
        else:
            cand = list(nodes)
        if self.core.running:                       # a live core only knows the servers in its config
            cand = [n for n in cand if n.id in self.cfg_ids]
        if cand:
            self._rstats = {}
            for k, v in self._real_test(cand, light, progress=emit("real")).items():
                out[k]["real"] = v
                if v and k in self._rstats:
                    out[k].update(self._rstats[k])
        return out

    def _test_failed(self, e):
        self.testing = False; self.servers.test_finished(); self.toast(e, "bad", 5000); self._job_end()

    def _real_test(self, nodes, light=False, progress=None):
        st = self.store.settings
        tags = [n.id for n in nodes]
        t = max(4.0, st.ping_timeout + 2)
        if self.core.running:
            return real_delay(self.core.api, st.clash_secret, tags, st.test_url, t, progress=progress,
                              rounds=1 if light else st.real_rounds, stats=self._rstats, workers=6 if light else 64)
        tmp = Core(name="test.json")
        api, mixed = free_port(), free_port()
        try:
            dropped = start_pruned(tmp, st.core_path, build_test_config(st, nodes, api, mixed), api, st.clash_secret)
            tags = [x for x in tags if x not in dropped]
            self._rstats = {}
            res = real_delay(tmp.api, st.clash_secret, tags, st.test_url, t, progress=progress,
                              rounds=st.real_rounds, stats=self._rstats)
            res.update({d: None for d in dropped})
            return res
        finally:
            tmp.stop()

    def tests_done(self, results):
        self.testing = False
        reals = {k: v["real"] for k, v in results.items() if "real" in v}
        if len(reals) >= 5 and not any(reals.values()):
            # every real test failed -> the test URL / core is the problem, not all servers. Don't punish them.
            for v in results.values(): v.pop("real", None)
            self.toast(tr("srv.real.suspect"), "warn", 7000)
        hidden, deleted = self.store.apply_results(results)
        ok = sum(1 for v in results.values()
                 if (v.get("real") or 0) > 0 or ("real" not in v and (v.get("tcp") or 0) > 0))
        self.servers.test_finished()
        self.refresh_all()
        self._job_end()
        if not self._test_auto:
            self.toast(tr("srv.done", digits(ok), digits(len(results)), digits(hidden), digits(deleted)), "ok")

    # ------------------------------------------------------------------ speed test
    def speed_test_ids(self, ids=None, scope="top"):
        """scope: sel (ids) | top (N best by ping) | all (every working server)."""
        if self.testing or self.speeding: return
        st = self.store.settings
        if not os.path.isfile(st.core_path):
            return self.toast(tr("srv.real.needcore"), "warn", 5000)
        pool = self.store.nodes(False)
        if scope == "all":
            nodes = [n for n in pool if self.store.score(n.id) is not None]
        elif scope == "sel" and ids:
            nodes = [n for n in pool if n.id in set(ids)]
        else:
            best = set(self.store.best_nodes(st.speed_top_n))
            nodes = [n for n in pool if n.id in best]
        nodes.sort(key=lambda n: self.store.score(n.id) or 1e9)
        if not nodes:
            return self.toast(tr("srv.runtest"), "warn")
        eta = estimate_seconds(len(nodes), st)
        if len(nodes) > 30 and QMessageBox.question(self, tr("srv.speedtest"), tr("srv.speed.confirm", digits(len(nodes)), digits(max(1, eta // 60)))) != QMessageBox.Yes:
            return
        self.speeding = True; self._speed_cancel = False

        def go():
            self.servers.speed_started()
            def prog(x):
                nid, mbps, done, total = x
                self.servers.model.live_speed[nid] = mbps
                if mbps: self.store.set_speed(nid, mbps)
                self.servers.speed_progress(done, total)
            self.run(speed_test, st, nodes, cancel=lambda: self._speed_cancel, on_done=self.speed_done,
                     progress=prog, on_fail=self._speed_failed)
        self.with_disconnect(go, "srv.speed.disconnect")      # the test core would otherwise go through the live VPN

    def speed_cancel(self):
        self._speed_cancel = True

    def _speed_end(self):
        self.speeding = False; self.servers.speed_finished(); self._job_end()

    def _speed_failed(self, e):
        self._speed_end(); self.toast(e, "bad", 5000)

    def speed_done(self, res):
        self._speed_end(); self.refresh_all()
        good = [(v, k) for k, v in res.items() if v]
        if good:
            v, k = max(good)
            self.toast(tr("srv.speed.done", self.node_name(k), digits(f"{v:.1f}")), "ok", 5000)
        else:
            self.toast(tr("srv.speed.none"), "warn", 5000)

    # ------------------------------------------------------------------ service test (Telegram / YouTube / Instagram …)
    def open_service_test(self):
        from .pages.services_dialog import ServiceDialog
        self._svc = ServiceDialog(self)
        self._svc.show(); self._svc.raise_()

    def unhide_all(self):
        self.store.unhide_all(); self.refresh_all()

    def select_best(self):
        best = self.store.best_nodes(1)
        if not best:
            return self.toast(tr("srv.runtest"), "warn")
        self.choose(best[0])

    def choose(self, nid):
        if not nid: return
        self.store.settings.selected = nid; self.store.save()
        if self.core.running:
            try:
                api_request(self.core.api, self.store.settings.clash_secret, "PUT", "/proxies/proxy", {"name": nid})
            except Exception as e:
                self.toast(tr("msg.switchfail", e), "bad")
        self.home.set_server(self.node_name(nid), self.store.best_ms(nid))
        self.servers.refresh()

    # ------------------------------------------------------------------ connection
    def toggle(self):
        if self.state == "connecting": return
        self._reconnect_after = False                  # the user's click always wins over a pending auto-reconnect
        self.vpn_off() if self.core.running else self.vpn_on()

    def reconnect(self):
        if self._reconnecting: return
        self._reconnecting = True
        self.vpn_off()
        QTimer.singleShot(500, lambda: (setattr(self, "_reconnecting", False), self.vpn_on()))

    def _set_state(self, s):
        self.state = s
        self.home.set_state(s)
        self.tray.setIcon(logo.tray_icon(s))

    def vpn_on(self):
        st = self.store.settings
        if self.core.running or self.state == "connecting": return
        if st.mode == "tun" and not is_admin():
            if QMessageBox.question(self, tr("msg.admin.title"), tr("msg.admin")) == QMessageBox.Yes:
                relaunch_as_admin(); self.quit_app()
            return
        nodes = self.store.nodes(include_hidden=False)
        pings = {n.id: self.store.score(n.id) for n in nodes}
        try:
            if not nodes: raise ValueError(tr("nodes.none"))
            cfg = build_config(st, nodes, pings)
            self.cfg_ids = {o["tag"] for o in cfg["outbounds"]}
        except Exception as e:
            return QMessageBox.warning(self, tr("msg.cantconnect"), str(e))
        self._set_state("connecting")

        def go():
            if self._stopper is not None:                # previous core still shutting down (TUN adapter / ports)
                self._stopper.join(10)
            dropped = start_pruned(self.core, st.core_path, cfg, st.clash_port, st.clash_secret)
            if st.mode == "system_proxy":
                set_system_proxy(True, st.mixed_port)
            return dropped

        def ok(dropped):
            if dropped:                      # servers sing-box refused (corrupt entries in public lists)
                self.store.mark_invalid(dropped); self.cfg_ids -= set(dropped); self.servers.refresh()
                self.toast(tr("msg.dropped", digits(len(dropped))), "warn", 5000)
            self.t0 = time.time(); self.last_now = ""
            self._set_state("on")
            self.poller = StatsPoller(self.core); self.poller.tick.connect(self.on_tick); self.poller.start()

        def bad(e):
            self._set_state("off")
            QMessageBox.critical(self, tr("msg.connfail"), e)
        self.run(go, on_done=ok, on_fail=bad)

    def vpn_off(self):
        if self.poller:
            p = self.poller; self.poller = None
            p.stop()
            try: p.tick.disconnect(self.on_tick)
            except Exception: pass
            self._old_pollers.append(p)                  # keep a reference until the thread really ends: destroying a
            p.finished.connect(lambda p=p: self._old_pollers.remove(p) if p in self._old_pollers else None)  # running QThread aborts the whole app
        try:
            if self.store.settings.mode == "system_proxy": set_system_proxy(False)
        except Exception:
            pass
        core = self.core
        self._stopper = threading.Thread(target=core.stop, daemon=True)   # teardown can take seconds: do it off the UI thread
        self._stopper.start()
        self._set_state("off")
        self.home.refresh()
        if getattr(self, "_after_tune_reconnect", False):
            self._after_tune_reconnect = False

    def on_tick(self, su, sd, tu, td, now):
        self.home.tick(su, sd, tu, td, time.time() - self.t0)
        if now:
            ms = self.store.best_ms(now)
            self.home.set_server((tr("home.auto") + " → " if self.store.settings.selected == "auto" else "") + self.node_name(now), ms)
            if self.store.settings.selected == "auto" and self.last_now and now != self.last_now:
                self.toast(tr("msg.autoswitched", self.node_name(now)), "info")
            self.last_now = now

    # ------------------------------------------------------------------ lifecycle
    def closeEvent(self, e):
        if not self.store.settings.close_to_tray:
            e.accept(); self.quit_app(); return
        e.ignore(); self.hide()
        self.tray.showMessage(tr("app.name"), tr("msg.trayrun"), QSystemTrayIcon.Information, 1500)

    def quit_app(self):
        """Fast, clean exit: restore the system proxy, kill every sing-box we started, then leave immediately
        (worker threads must not be able to keep the process alive)."""
        try:
            if self.store.settings.mode == "system_proxy": set_system_proxy(False)
        except Exception:
            pass
        try:
            self.store.save()
        except Exception:
            pass
        Core.kill_all()
        self.tray.hide()
        os._exit(0)
