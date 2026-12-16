import dataclasses
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QComboBox, QSpinBox, QDoubleSpinBox,
                               QLineEdit, QFileDialog)
from ..i18n import tr
from ..theme import PAL
from ..models import Settings
from ..widgets import ibtn, card, label, page_header, Toggle, SettingRow, icon, hline

# (key, kind, extra)  — labels/help/options come from i18n: set.<key>, help.<key>, opt.<key>.<value>
SPEC = [
 ("app", "sliders", [
    ("language", "choice", ["fa", "en"]), ("theme", "choice", ["dark", "light"]),
    ("start_with_windows", "bool", None), ("start_minimized", "bool", None), ("close_to_tray", "bool", None), ("auto_connect", "bool", None)]),
 ("conn", "globe", [
    ("mode", "choice", ["tun", "system_proxy"]), ("core_path", "path", None),
    ("mixed_port", "int", (1024, 65535)), ("clash_port", "int", (1024, 65535)),
    ("tun_stack", "choice", ["mixed", "system", "gvisor"]), ("tun_mtu", "int", (1280, 9000)),
    ("strict_route", "bool", None), ("bypass_lan", "bool", None), ("allow_lan", "bool", None),
    ("ipv6", "bool", None), ("sniff", "bool", None)]),
 ("dns", "globe", [
    ("dns_remote", "str", None), ("dns_direct", "str", None),
    ("dns_strategy", "choice", ["ipv4_only", "prefer_ipv4", ""])]),
 ("anti", "shield", [
    ("fragment", "bool", None), ("fragment_delay", "str", None), ("record_fragment", "bool", None),
    ("mux", "bool", None), ("mux_protocol", "choice", ["h2mux", "smux", "yamux"]), ("mux_max_conn", "int", (1, 16))]),
 ("ping", "bolt", [
    ("ping_method", "choice", ["both", "tcp", "real"]), ("ping_timeout", "float", (0.3, 15)), ("ping_retries", "int", (0, 5)), ("real_rounds", "int", (1, 7)),
    ("ping_concurrency", "int", (10, 2000)), ("test_url", "str", None), ("ping_after_update", "bool", None),
    ("ping_on_start", "bool", None), ("ping_bg_minutes", "int", (0, 1440)), ("real_test_limit", "int", (0, 5000)),
    ("speed_url", "str", None), ("speed_seconds", "int", (2, 30)), ("speed_max_mb", "int", (5, 500)),
    ("speed_top_n", "int", (1, 200)), ("speed_parallel", "int", (1, 8)), ("svc_top_n", "int", (1, 40)), ("max_config_nodes", "int", (5, 2000))]),
 ("health", "eye", [
    ("health_policy", "choice", ["hide", "delete", "off"]), ("health_threshold", "int", (1, 50))]),
 ("auto", "star", [
    ("auto_best", "bool", None), ("auto_interval", "str", None), ("auto_tolerance", "int", (0, 2000)),
    ("auto_top_n", "int", (1, 500))]),
 ("subs", "sub", [("builtin_sub", "bool", None), ("sub_update_hours", "int", (0, 720)), ("sub_user_agent", "str", None)]),
 ("adv", "logs", [("log_level", "choice", ["warn", "info", "debug", "error"])]),
]
RECOMMENDED = {}


class SettingsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        self.ctrl: dict = {}
        self.rows: list = []
        self.groups: list = []
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(12)
        top = QHBoxLayout(); top.addWidget(page_header(tr("nav.settings")), 1)
        self.search = QLineEdit(); self.search.setPlaceholderText(tr("st.search")); self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(260); self.search.addAction(QIcon(icon("search", PAL["muted"], 16)), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self._filter); top.addWidget(self.search)
        v.addLayout(top)
        sc = QScrollArea(); sc.setWidgetResizable(True); v.addWidget(sc, 1)
        inner = QWidget(); inner.setObjectName("page"); sc.setWidget(inner)
        col = QVBoxLayout(inner); col.setContentsMargins(0, 0, 8, 0); col.setSpacing(14)
        for gid, ico, items in SPEC:
            c = card(); cl = QVBoxLayout(c); cl.setContentsMargins(20, 16, 20, 12); cl.setSpacing(0)
            hd = QHBoxLayout(); pic = label(); pic.setPixmap(icon(ico, PAL["accent2"], 20)); hd.addWidget(pic)
            hd.addWidget(label(tr("grp." + gid), "h2")); hd.addStretch(1); cl.addLayout(hd); cl.addSpacing(6)
            rows = []
            for key, kind, extra in items:
                r = self._make(key, kind, extra)
                if len(rows): cl.addWidget(hline())
                cl.addWidget(r); rows.append(r); self.rows.append(r)
            self.groups.append((c, rows)); col.addWidget(c)
        col.addStretch(1)
        bar = QHBoxLayout()
        rs = ibtn(tr("st.reset"), "refresh"); rs.clicked.connect(self.reset)
        sv = ibtn(tr("st.save"), "save", "primary"); sv.clicked.connect(self.save)
        bar.addWidget(rs); bar.addStretch(1); bar.addWidget(label(tr("st.restart"), "faint")); bar.addWidget(sv)
        v.addLayout(bar)
        self.load()

    def _make(self, key, kind, extra):
        if kind == "bool":
            wd = Toggle()
        elif kind == "int":
            wd = QSpinBox(); wd.setRange(*extra); wd.setMinimumWidth(130); wd.setAlignment(Qt.AlignCenter)
        elif kind == "float":
            wd = QDoubleSpinBox(); wd.setRange(*extra); wd.setSingleStep(0.5); wd.setMinimumWidth(130); wd.setAlignment(Qt.AlignCenter)
        elif kind == "choice":
            wd = QComboBox(); wd.setMinimumWidth(260)
            for val in extra:
                wd.addItem(tr(f"opt.{key}.{val}"), val)
        elif kind == "path":
            wd = QWidget(); h = QHBoxLayout(wd); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            e = QLineEdit(); e.setMinimumWidth(240); h.addWidget(e, 1)
            b = ibtn("", "folder"); b.setToolTip(tr("st.browse")); b.clicked.connect(self._browse); h.addWidget(b)
            d = ibtn(tr("st.dlcore"), "download"); d.clicked.connect(self.w.get_core); h.addWidget(d)
            wd.edit = e
        else:
            wd = QLineEdit(); wd.setMinimumWidth(300)
        self.ctrl[key] = (wd, kind)
        return SettingRow(key, wd)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "sing-box.exe", "", "Executable (*.exe)")
        if f: self.ctrl["core_path"][0].edit.setText(f)

    def _filter(self, t):
        t = t.strip().lower()
        for g, rows in self.groups:
            vis = 0
            for r in rows:
                ok = not t or t in r.property("search")
                r.setVisible(ok); vis += ok
            g.setVisible(vis > 0)

    def load(self):
        st = self.w.store.settings
        for key, (wd, kind) in self.ctrl.items():
            val = getattr(st, key)
            if kind == "bool": wd.setChecked(bool(val))
            elif kind in ("int", "float"): wd.setValue(val)
            elif kind == "choice": wd.setCurrentIndex(max(0, wd.findData(val)))
            elif kind == "path": wd.edit.setText(str(val))
            else: wd.setText(str(val))

    def collect(self) -> dict:
        out = {}
        for key, (wd, kind) in self.ctrl.items():
            if kind == "bool": out[key] = wd.isChecked()
            elif kind in ("int", "float"): out[key] = wd.value()
            elif kind == "choice": out[key] = wd.currentData()
            elif kind == "path": out[key] = wd.edit.text().strip()
            else: out[key] = wd.text().strip()
        return out

    def save(self):
        self.w.apply_settings(self.collect())

    def reset(self):
        keep = {k: getattr(self.w.store.settings, k) for k in
                ("apps", "custom_rules", "core_path", "clash_secret", "selected", "language", "theme")}
        d = dataclasses.asdict(Settings())
        d.update(keep)
        self.w.apply_settings(d)
        self.load()
