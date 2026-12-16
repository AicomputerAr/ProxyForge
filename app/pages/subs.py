import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QComboBox, QDialog,
                               QLineEdit, QPlainTextEdit, QApplication, QMessageBox, QFileDialog)
from ..i18n import tr, digits
from ..theme import PAL
from ..utils import human_bytes
from ..parser import extract_links
from ..widgets import ibtn, card, label, page_header, RingGauge, HelpButton, Toggle


class TextDialog(QDialog):
    def __init__(self, parent, title, fields, multiline=False, prefill=""):
        super().__init__(parent)
        self.setWindowTitle(title); self.setMinimumWidth(520)
        v = QVBoxLayout(self); v.setContentsMargins(22, 20, 22, 18); v.setSpacing(10)
        v.addWidget(label(title, "h2"))
        self.edits = []
        for lab in fields:
            v.addWidget(label(lab, "muted"))
            e = QPlainTextEdit() if multiline else QLineEdit()
            if multiline:
                e.setMinimumHeight(220); e.setPlainText(prefill)
            v.addWidget(e); self.edits.append(e)
        row = QHBoxLayout(); row.addStretch(1)
        c = ibtn(tr("common.cancel")); c.clicked.connect(self.reject)
        ok = ibtn(tr("common.ok"), "check", "primary"); ok.clicked.connect(self.accept); ok.setDefault(True)
        row.addWidget(c); row.addWidget(ok); v.addLayout(row)

    def values(self):
        return [e.toPlainText().strip() if isinstance(e, QPlainTextEdit) else e.text().strip() for e in self.edits]


class SubsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(14)
        v.addWidget(page_header(tr("nav.subs")))
        row = QHBoxLayout(); row.setSpacing(8)
        b1 = ibtn(tr("sub.addurl"), "plus", "primary"); b1.clicked.connect(self.add_url)
        b2 = ibtn(tr("sub.paste"), "link"); b2.clicked.connect(self.add_links)
        b3 = ibtn(tr("sub.updateall"), "refresh"); b3.clicked.connect(self.w.update_all)
        b4 = ibtn(tr("sub.import"), "folder"); b4.clicked.connect(self.import_file)
        b5 = ibtn(tr("sub.enableall"), "check"); b5.clicked.connect(lambda: (self.w.store.enable_all(), self.w.subs_activity_changed()))
        for b in (b1, b2, b4, b3, b5): row.addWidget(b)
        row.addStretch(1); v.addLayout(row)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True)
        self.inner = QWidget(); self.inner.setObjectName("page")
        self.col = QVBoxLayout(self.inner); self.col.setContentsMargins(0, 0, 6, 0); self.col.setSpacing(12)
        self.scroll.setWidget(self.inner); v.addWidget(self.scroll, 1)

    def refresh(self):
        while self.col.count():
            it = self.col.takeAt(0)
            wd = it.widget()
            if wd: wd.hide(); wd.setParent(None); wd.deleteLater()
        subs = self.w.store.subs
        if not subs:
            l = label(tr("sub.empty"), "muted"); l.setAlignment(Qt.AlignCenter); self.col.addWidget(l)
        for s in subs:
            self.col.addWidget(self._card(s))
        self.col.addStretch(1)

    def _card(self, s):
        c = card(); h = QHBoxLayout(c); h.setContentsMargins(18, 16, 18, 16); h.setSpacing(16)
        on = s.get("enabled", True); bi = s.get("builtin", False)
        tg = Toggle(on); tg.setToolTip(tr("sub.enabled"))
        tg.toggled.connect(lambda v, sid=s["id"]: (self.w.store.set_sub_enabled(sid, v), self.w.subs_activity_changed()))
        h.addWidget(tg)
        u = s.get("usage", {}); used = u.get("upload", 0) + u.get("download", 0); total = u.get("total", 0)
        g = RingGauge(86)
        frac = used / total if total else 0
        color = PAL["ok"] if frac < .7 else PAL["warn"] if frac < .9 else PAL["bad"]
        g.set_value(frac, digits(f"{frac * 100:.0f}%") if total else "∞", color if total else PAL["accent"])
        h.addWidget(g)
        col = QVBoxLayout(); col.setSpacing(3)
        col.addWidget(label(tr("sub.builtin.name") if bi else s["name"], "h2"))
        if bi: col.addWidget(label(tr("sub.builtin_note"), "faint"))
        if not on: col.addWidget(label(tr("sub.inactive"), "faint"))
        left = f"{human_bytes(used)} / {human_bytes(total)}" if total else f"{human_bytes(used)} · {tr('sub.unlimited')}"
        col.addWidget(label(f"{tr('sub.used')}: {digits(left)}", "muted"))
        if u.get("expire"):
            days = int((u["expire"] - time.time()) // 86400)
            exp = tr("sub.expired") if days < 0 else tr("sub.daysleft", digits(days))
            l = label(f"{tr('sub.expires')}: {digits(time.strftime('%Y-%m-%d', time.localtime(u['expire'])))} · {exp}", "muted")
            if days < 3: l.setStyleSheet(f"color:{PAL['bad']}")
            col.addWidget(l)
        else:
            col.addWidget(label(f"{tr('sub.expires')}: {tr('sub.never')}", "muted"))
        col.addWidget(label(tr("sub.servers", digits(len(s["links"]))) + " · " +
                            tr("sub.updated", digits(time.strftime("%m-%d %H:%M", time.localtime(s.get("updated", 0))))), "faint"))
        h.addLayout(col, 1)
        side = QVBoxLayout(); side.setSpacing(8)
        pr = QHBoxLayout(); pr.addWidget(label(tr("sub.policy"), "muted")); pr.addWidget(HelpButton("sub.policy", "help.health_policy"))
        side.addLayout(pr)
        cb = QComboBox()
        for k in ("inherit", "hide", "delete", "off"):
            cb.addItem(tr("sub.pol." + k), k)
        cb.setCurrentIndex(max(0, cb.findData(s.get("health_policy", "inherit"))))
        cb.currentIndexChanged.connect(lambda _=0, sid=s["id"], cb=cb: self.w.store.set_sub_policy(sid, cb.currentData()))
        side.addWidget(cb)
        btns = QHBoxLayout()
        if s.get("url"):
            up = ibtn(tr("sub.update"), "refresh"); up.clicked.connect(lambda _=False, sid=s["id"]: self.w.update_subs([sid])); btns.addWidget(up)
        so = ibtn(tr("sub.solo"), "star"); so.clicked.connect(lambda _=False, sid=s["id"]: (self.w.store.solo_sub(sid), self.w.subs_activity_changed())); btns.addWidget(so)
        if not bi:
            rm = ibtn(tr("sub.remove"), "trash", "danger"); rm.clicked.connect(lambda _=False, sid=s["id"]: self.remove(sid)); btns.addWidget(rm)
        side.addLayout(btns)
        h.addLayout(side)
        return c

    def add_url(self):
        d = TextDialog(self, tr("sub.url.title"), [tr("sub.url.label"), tr("sub.name.label")])
        d.edits[0].setText(QApplication.clipboard().text() if QApplication.clipboard().text().startswith("http") else "")
        if d.exec():
            url, name = d.values()
            if url: self.w.add_sub_url(url, name)

    def add_links(self):
        cb = QApplication.clipboard().text()
        d = TextDialog(self, tr("sub.paste"), [""], multiline=True, prefill=cb if "://" in cb else "")
        if d.exec():
            links = extract_links(d.values()[0])
            if not links:
                return self.w.toast(tr("sub.nolinks"), "bad")
            self.w.store.add_sub(tr("sub.manual"), "", {"links": links, "usage": {}, "updated": int(time.time())})
            self.w.refresh_all()

    def import_file(self):
        fs, _ = QFileDialog.getOpenFileNames(self, tr("sub.import.title"), "",
                                             "Config (*.npv *.npv2 *.npv3 *.npv4 *.txt *.json *.conf);;All (*)")
        if fs: self.w.import_files(fs)

    def remove(self, sid):
        if QMessageBox.question(self, tr("sub.remove"), tr("sub.confirm_remove")) == QMessageBox.Yes:
            self.w.store.remove_sub(sid); self.w.refresh_all()
