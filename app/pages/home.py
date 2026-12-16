from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QProgressBar
from ..i18n import tr, digits
from ..theme import PAL, ping_color
from ..utils import human_bytes, fmt_duration
from ..widgets import ibtn, card, label, page_header, StatTile, ConnectButton, TrafficChart, icon, hline


class HomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(14)
        v.addWidget(page_header(tr("nav.home")))
        row = QHBoxLayout(); row.setSpacing(14); v.addLayout(row, 1)

        # ---- connect card
        c = card(); cl = QVBoxLayout(c); cl.setContentsMargins(24, 22, 24, 22); cl.setSpacing(8); c.setFixedWidth(320)
        cl.addStretch(1)
        self.btn = ConnectButton(); self.btn.clicked.connect(self.w.toggle)
        cl.addWidget(self.btn, 0, Qt.AlignHCenter)
        self.status = label(tr("home.disconnected"), "h1"); self.status.setAlignment(Qt.AlignCenter); cl.addWidget(self.status)
        self.hint = label(tr("home.tap"), "muted"); self.hint.setAlignment(Qt.AlignCenter); cl.addWidget(self.hint)
        cl.addSpacing(6); cl.addWidget(hline()); cl.addSpacing(4)
        self.server = label("", "h2"); self.server.setAlignment(Qt.AlignCenter); self.server.setWordWrap(True); cl.addWidget(self.server)
        self.ping = label("", "muted"); self.ping.setAlignment(Qt.AlignCenter); cl.addWidget(self.ping)
        cl.addStretch(1)
        row.addWidget(c)

        # ---- right column
        rc = QVBoxLayout(); rc.setSpacing(14); row.addLayout(rc, 1)
        tiles = QGridLayout(); tiles.setSpacing(10)
        self.t_down = StatTile("down", tr("home.down"), PAL["accent2"]); self.t_up = StatTile("up", tr("home.up"), PAL["violet"])
        self.t_ses = StatTile("download", tr("home.session"), PAL["accent"]); self.t_time = StatTile("clock", tr("home.uptime"), PAL["ok"])
        for i, t in enumerate((self.t_down, self.t_up, self.t_ses, self.t_time)): tiles.addWidget(t, 0, i)
        rc.addLayout(tiles)
        cc = card(); ccl = QVBoxLayout(cc); ccl.setContentsMargins(20, 16, 20, 14)
        ccl.addWidget(label(tr("home.traffic"), "h2"))
        self.chart = TrafficChart(); ccl.addWidget(self.chart, 1)
        rc.addWidget(cc, 1)

        bot = QHBoxLayout(); bot.setSpacing(14); rc.addLayout(bot)
        # servers summary
        sc = card(); sl = QVBoxLayout(sc); sl.setContentsMargins(18, 14, 18, 14); sl.setSpacing(8)
        self.s_alive = StatTile("check", tr("home.alive"), PAL["ok"]); sl.addWidget(self.s_alive)
        b1 = ibtn(tr("home.test"), "bolt", "primary"); b1.clicked.connect(self.w.test_all)
        b2 = ibtn(tr("home.best"), "star"); b2.clicked.connect(self.w.select_best)
        b4 = ibtn(tr("svc.open"), "globe"); b4.clicked.connect(self.w.open_service_test)
        sl.addWidget(b1); sl.addWidget(b2); sl.addWidget(b4)
        bot.addWidget(sc, 1)
        # usage
        uc = card(); ul = QVBoxLayout(uc); ul.setContentsMargins(18, 14, 18, 14); ul.setSpacing(6)
        ul.addWidget(label(tr("home.usage"), "h2"))
        self.u_name = label("", "muted"); self.u_bar = QProgressBar(); self.u_bar.setRange(0, 1000); self.u_txt = label("", "faint")
        self.u_none = label(tr("home.nosub"), "muted", wrap=True)
        self.u_add = ibtn(tr("home.addsub"), "plus", "primary"); self.u_add.clicked.connect(lambda: self.w.goto("subs"))
        for x in (self.u_name, self.u_bar, self.u_txt, self.u_none, self.u_add): ul.addWidget(x)
        bot.addWidget(uc, 1)
        # smart CTA
        mc = card(); ml = QVBoxLayout(mc); ml.setContentsMargins(18, 14, 18, 14); ml.setSpacing(8)
        pic = label(); pic.setPixmap(icon("wand", PAL["accent2"], 28)); ml.addWidget(pic)
        ml.addWidget(label(tr("home.smartcta"), "muted", wrap=True)); ml.addStretch(1)
        b3 = ibtn(tr("home.smartbtn"), "wand", "primary"); b3.clicked.connect(lambda: self.w.goto("smart")); ml.addWidget(b3)
        bot.addWidget(mc, 1)
        self.set_state("off")
        self.refresh()

    # ------------------------------------------------------------------
    def set_state(self, state):
        self.btn.set_state(state)
        txt = {"off": "home.disconnected", "connecting": "home.connecting", "on": "home.connected"}[state]
        self.status.setText(tr(txt))
        col = {"off": PAL["text"], "connecting": PAL["accent"], "on": PAL["ok"]}[state]
        self.status.setStyleSheet(f"color:{col}")
        self.hint.setText(tr("home.tap") if state == "off" else tr("mode." + self.w.store.settings.mode))
        if state == "off":
            self.chart.reset()
            for t in (self.t_down, self.t_up): t.set("0 B/s")
            self.t_time.set("00:00:00")

    def tick(self, su, sd, tu, td, up_sec):
        self.chart.push(su, sd)
        self.t_down.set(digits(human_bytes(sd) + "/s")); self.t_up.set(digits(human_bytes(su) + "/s"))
        self.t_ses.set(digits(human_bytes(tu + td))); self.t_time.set(digits(fmt_duration(up_sec)))

    def set_server(self, name, ms):
        self.server.setText(name or (tr("home.auto") if self.w.store.settings.selected == "auto" else "—"))
        if ms and ms > 0:
            self.ping.setText(f"{tr('home.ping')}: {digits(f'{ms} ms')}"); self.ping.setStyleSheet(f"color:{ping_color(ms)}")
        else:
            self.ping.setText(""); 

    def refresh(self):
        st = self.w.store
        nodes = st.nodes(); vis = st.nodes(False)
        alive = sum(1 for n in vis if st.best_ms(n.id))
        self.s_alive.set(digits(f"{alive} / {len(vis)}"))
        if not self.w.core.running:
            sel = st.settings.selected
            self.set_server(tr("home.auto") if sel == "auto" else self.w.node_name(sel), st.best_ms(sel) if sel != "auto" else None)
        sub = next((s for s in st.subs if s.get("usage", {}).get("total")), st.subs[0] if st.subs else None)
        has = sub is not None
        for x in (self.u_name, self.u_bar, self.u_txt): x.setVisible(has)
        self.u_none.setVisible(not has); self.u_add.setVisible(not has)
        if has:
            u = sub.get("usage", {}); used = u.get("upload", 0) + u.get("download", 0); total = u.get("total", 0)
            self.u_name.setText(sub["name"]); self.u_bar.setValue(int(min(used / total, 1) * 1000) if total else 0)
            self.u_txt.setText(digits(f"{human_bytes(used)} / {human_bytes(total)}" if total else f"{human_bytes(used)} / ∞"))
