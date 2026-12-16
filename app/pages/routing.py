import os
import psutil
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QScrollArea, QFileDialog, QDialog,
                               QListWidget, QLineEdit, QFrame, QPushButton, QAbstractItemView, QMenu)
from ..i18n import tr, digits
from ..theme import PAL
from ..widgets import ibtn, card, label, page_header, HelpButton, hline
from .subs import TextDialog

ACTIONS = ("proxy", "direct", "block")
TYPES = ["domain_suffix", "domain", "domain_keyword", "ip_cidr", "process_name"]


class ActionSeg(QWidget):
    """Three-way segmented control: VPN / Bypass / Block."""
    def __init__(self, cur, on_change):
        super().__init__()
        self.cur, self.cb = cur, on_change
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
        self.btns = {}
        for a in ACTIONS:
            b = QPushButton(tr("rt.act." + a)); b.setCheckable(True); b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=a: self.pick(a)); h.addWidget(b); self.btns[a] = b
        self.paint()

    def paint(self):
        col = {"proxy": PAL["accent"], "direct": PAL["ok"], "block": PAL["bad"]}
        for a, b in self.btns.items():
            on = a == self.cur; b.setChecked(on)
            b.setStyleSheet(f"QPushButton{{border-radius:9px;padding:5px 12px;font-size:12px;"
                            f"background:{col[a] if on else PAL['surface2']};color:{'white' if on else PAL['muted']};"
                            f"border:1px solid {col[a] if on else PAL['border']};}}")

    def pick(self, a):
        self.cur = a; self.paint(); self.cb(a)


class AppPicker(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("rt.picker.title")); self.resize(440, 520)
        v = QVBoxLayout(self); v.setContentsMargins(20, 18, 20, 16); v.setSpacing(10)
        v.addWidget(label(tr("rt.picker.title"), "h2")); v.addWidget(label(tr("rt.picker.hint"), "muted"))
        self.s = QLineEdit(); self.s.setPlaceholderText(tr("rt.picker.search")); v.addWidget(self.s)
        self.l = QListWidget(); self.l.setSelectionMode(QAbstractItemView.ExtendedSelection); v.addWidget(self.l, 1)
        names = set()
        for p in psutil.process_iter(["name"]):
            n = p.info.get("name")
            if n and n.lower().endswith(".exe") and n.lower() not in ("system", "registry"):
                names.add(n)
        for n in sorted(names, key=str.lower):
            self.l.addItem(n)
        self.s.textChanged.connect(lambda t: [self.l.item(i).setHidden(t.lower() not in self.l.item(i).text().lower())
                                              for i in range(self.l.count())])
        row = QHBoxLayout(); row.addStretch(1)
        c = ibtn(tr("common.cancel")); c.clicked.connect(self.reject)
        ok = ibtn(tr("common.ok"), "check", "primary"); ok.clicked.connect(self.accept)
        row.addWidget(c); row.addWidget(ok); v.addLayout(row)

    def picked(self):
        return [i.text() for i in self.l.selectedItems()]


class RoutingPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(12)
        v.addWidget(page_header(tr("nav.routing"), tr("rt.sub.apps")))
        sc = QScrollArea(); sc.setWidgetResizable(True); v.addWidget(sc, 1)
        inner = QWidget(); inner.setObjectName("page"); sc.setWidget(inner)
        col = QVBoxLayout(inner); col.setContentsMargins(0, 0, 6, 0); col.setSpacing(14)

        # ---------------- apps card
        self.c1 = card(); a = QVBoxLayout(self.c1); a.setContentsMargins(20, 18, 20, 18); a.setSpacing(10)
        hd = QHBoxLayout(); hd.addWidget(label(tr("rt.title.apps"), "h2")); hd.addWidget(HelpButton("rt.title.apps", "rt.help.apps")); hd.addStretch(1)
        a.addLayout(hd)
        dr = QHBoxLayout(); dr.addWidget(label(tr("rt.default"), "muted"))
        self.default = QComboBox(); self.default.addItem(tr("rt.def.proxy"), "proxy"); self.default.addItem(tr("rt.def.direct"), "direct")
        self.default.currentIndexChanged.connect(self.save); dr.addWidget(self.default, 1); a.addLayout(dr)
        a.addWidget(hline())
        self.apps_col = QVBoxLayout(); self.apps_col.setSpacing(6); a.addLayout(self.apps_col)
        br = QHBoxLayout()
        b1 = ibtn(tr("rt.add.running"), "plus", "primary"); b1.clicked.connect(self.pick_running)
        b2 = ibtn(tr("rt.add.file"), "folder"); b2.clicked.connect(self.pick_file)
        br.addWidget(b1); br.addWidget(b2); br.addStretch(1); a.addLayout(br)
        a.addWidget(label(tr("rt.tun_note"), "faint"))
        col.addWidget(self.c1)

        # ---------------- rules card
        self.c2 = card(); r = QVBoxLayout(self.c2); r.setContentsMargins(20, 18, 20, 18); r.setSpacing(10)
        r.addWidget(label(tr("rt.title.rules"), "h2")); r.addWidget(label(tr("rt.sub.rules"), "muted"))
        r.addWidget(hline())
        self.rules_col = QVBoxLayout(); self.rules_col.setSpacing(6); r.addLayout(self.rules_col)
        br = QHBoxLayout()
        b3 = ibtn(tr("rt.addrule"), "plus", "primary"); b3.clicked.connect(self.add_rule)
        b4 = ibtn(tr("rt.preset"), "star"); b4.clicked.connect(self.presets)
        br.addWidget(b3); br.addWidget(b4); br.addStretch(1); r.addLayout(br)
        col.addWidget(self.c2); col.addStretch(1)
        self.load()

    # ------------------------------------------------ rows
    def _row(self, title, sub, action, on_action, on_remove):
        f = card("card2"); h = QHBoxLayout(f); h.setContentsMargins(14, 8, 10, 8); h.setSpacing(10)
        t = QVBoxLayout(); t.setSpacing(0); t.addWidget(label(title)); 
        if sub: t.addWidget(label(sub, "faint"))
        h.addLayout(t, 1)
        h.addWidget(ActionSeg(action, on_action))
        rm = ibtn("", "trash", "ghost", PAL["bad"]); rm.setFixedWidth(38); rm.clicked.connect(on_remove); h.addWidget(rm)
        return f

    def _clear(self, lay):
        while lay.count():
            it = lay.takeAt(0)
            wd = it.widget()
            if wd: wd.hide(); wd.setParent(None); wd.deleteLater()

    def load(self):
        st = self.w.store.settings
        self.default.blockSignals(True); self.default.setCurrentIndex(0 if st.default_action == "proxy" else 1); self.default.blockSignals(False)
        self._clear(self.apps_col); self._clear(self.rules_col)
        for ap in st.apps:
            self.apps_col.addWidget(self._row(ap["name"], "", ap["action"],
                                              lambda act, ap=ap: self._set(ap, act), lambda _=False, ap=ap: self._rm(st.apps, ap)))
        if not st.apps:
            self.apps_col.addWidget(label("—", "faint"))
        for ru in st.custom_rules:
            self.rules_col.addWidget(self._row(ru["value"], tr("rt.type." + ru["type"]), ru["action"],
                                               lambda act, ru=ru: self._set(ru, act), lambda _=False, ru=ru: self._rm(st.custom_rules, ru)))
        if not st.custom_rules:
            self.rules_col.addWidget(label("—", "faint"))

    def _set(self, item, act):
        item["action"] = act; self.save(reload=False)

    def _rm(self, lst, item):
        lst.remove(item); self.save()

    def save(self, *_, reload=True):
        self.w.store.settings.default_action = self.default.currentData()
        self.w.store.save(); self.w.routing_changed()
        if reload: self.load()

    # ------------------------------------------------ actions
    def _add_apps(self, names):
        st = self.w.store.settings
        have = {a["name"].lower() for a in st.apps}
        for n in names:
            if n.lower() not in have:
                st.apps.append({"name": n, "action": "direct"})
        self.save()

    def pick_running(self):
        d = AppPicker(self)
        if d.exec(): self._add_apps(d.picked())

    def pick_file(self):
        fs, _ = QFileDialog.getOpenFileNames(self, tr("rt.add.file"), "", "Executable (*.exe)")
        if fs: self._add_apps([os.path.basename(f) for f in fs])

    def add_rule(self):
        d = QDialog(self); d.setWindowTitle(tr("rt.addrule")); d.setMinimumWidth(420)
        v = QVBoxLayout(d); v.setContentsMargins(22, 20, 22, 18); v.setSpacing(8)
        v.addWidget(label(tr("rt.addrule"), "h2"))
        v.addWidget(label(tr("rt.col.type"), "muted")); t = QComboBox()
        for x in TYPES: t.addItem(tr("rt.type." + x), x)
        v.addWidget(t)
        v.addWidget(label(tr("rt.col.value"), "muted")); e = QLineEdit(); v.addWidget(e)
        v.addWidget(label(tr("rt.col.action"), "muted")); a = QComboBox()
        for x in ACTIONS: a.addItem(tr("rt.act." + x), x)
        a.setCurrentIndex(1); v.addWidget(a)
        row = QHBoxLayout(); row.addStretch(1)
        c = ibtn(tr("common.cancel")); c.clicked.connect(d.reject)
        ok = ibtn(tr("common.ok"), "check", "primary"); ok.clicked.connect(d.accept)
        row.addWidget(c); row.addWidget(ok); v.addLayout(row)
        if d.exec() and e.text().strip():
            self.w.store.settings.custom_rules.append({"type": t.currentData(), "value": e.text().strip(), "action": a.currentData()})
            self.save()

    def presets(self):
        m = QMenu(self)
        m.addAction(tr("rt.preset.ir"), lambda: self._preset([("domain_suffix", "ir", "direct")]))
        m.exec(self.cursor().pos())

    def _preset(self, items):
        st = self.w.store.settings
        for t, val, act in items:
            if not any(r["type"] == t and r["value"] == val for r in st.custom_rules):
                st.custom_rules.append({"type": t, "value": val, "action": act})
        self.save()
