import math, os
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton, QProgressBar, QTableWidget,
                               QTableWidgetItem, QHeaderView, QAbstractItemView, QMessageBox)
from ..i18n import tr, digits
from ..theme import PAL
from ..services import SERVICES, service_test, svc_score
from ..widgets import ibtn, label, hline

DEFAULT_ON = ("telegram", "youtube", "instagram")


class ServiceDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.w = win
        self.setWindowTitle(tr("svc.open")); self.resize(960, 620)
        self._cancel = False; self.running = False
        self.res: dict = {}; self.names: dict = {}; self.rows: dict = {}
        v = QVBoxLayout(self); v.setContentsMargins(22, 18, 22, 16); v.setSpacing(10)
        v.addWidget(label(tr("svc.title"), "h2")); v.addWidget(label(tr("svc.sub"), "muted", wrap=True))
        r = QHBoxLayout(); r.setSpacing(8)
        r.addWidget(label(tr("svc.scope"), "muted"))
        self.scope = QComboBox(); self.scope.setMinimumWidth(240)
        st = win.store.settings
        self.scope.addItem(tr("svc.scope.current"), "current")
        self.scope.addItem(tr("svc.scope.top", digits(st.svc_top_n)), "top")
        self.scope.addItem(tr("svc.scope.sel"), "sel")
        self.scope.addItem(tr("svc.scope.all"), "all")
        self.scope.setCurrentIndex(1)
        r.addWidget(self.scope); r.addSpacing(10); r.addWidget(label(tr("svc.services"), "muted"))
        self.chips = {}
        for k in SERVICES:
            b = QPushButton(tr("svc." + k)); b.setObjectName("chip"); b.setCheckable(True); b.setChecked(k in DEFAULT_ON)
            b.setCursor(Qt.PointingHandCursor); r.addWidget(b); self.chips[k] = b
        r.addStretch(1)
        self.btn = ibtn(tr("svc.start"), "bolt", "primary"); self.btn.clicked.connect(self.start); r.addWidget(self.btn)
        v.addLayout(r)
        self.prog = QProgressBar(); self.prog.setRange(0, 1000); self.prog.setVisible(False); v.addWidget(self.prog)
        self.status = label("", "muted"); v.addWidget(self.status)
        self.table = QTableWidget(0, 0)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(38); self.table.setShowGrid(False)
        v.addWidget(self.table, 1)
        v.addWidget(label(tr("svc.legend"), "faint"))
        v.addWidget(hline())
        self.best_row = QHBoxLayout(); self.best_row.setSpacing(8); v.addLayout(self.best_row)

    # ------------------------------------------------------------------ helpers
    def _services(self):
        return [k for k, b in self.chips.items() if b.isChecked()]

    def _nodes(self):
        w, st = self.w, self.w.store.settings
        pool = w.store.nodes(False)
        sc = self.scope.currentData()
        if sc == "current":
            sel = st.selected
            if sel == "auto":
                sel = w.last_now if (w.core.running and w.last_now) else (w.store.best_nodes(1) or [None])[0]
            return [n for n in pool if n.id == sel]
        if sc == "sel":
            ids = {w.servers.model.rows[i.row()].id for i in w.servers.table.selectionModel().selectedRows()}
            return [n for n in pool if n.id in ids]
        ranked = sorted((n for n in pool if w.store.score(n.id) is not None), key=lambda n: w.store.score(n.id))
        return ranked if sc == "all" else ranked[:st.svc_top_n]

    def _setup_table(self, nodes, services):
        self.table.clear()
        self.table.setColumnCount(len(services) + 2); self.table.setRowCount(len(nodes))
        self.table.setHorizontalHeaderLabels([tr("svc.col.server")] + [tr("svc." + s) for s in services] + [tr("svc.col.score")])
        hh = self.table.horizontalHeader(); hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, len(services) + 2):
            hh.setSectionResizeMode(c, QHeaderView.Interactive); self.table.setColumnWidth(c, 150)
        self.rows = {}
        for i, n in enumerate(nodes):
            it = QTableWidgetItem(n.name); it.setData(Qt.UserRole, n.id); self.table.setItem(i, 0, it)
            self.rows[n.id] = i
            self.names[n.id] = n.name
            for c in range(1, len(services) + 2):
                x = QTableWidgetItem("…" if c <= len(services) else "—"); x.setTextAlignment(Qt.AlignCenter); self.table.setItem(i, c, x)

    @staticmethod
    def _fmt(r):
        if not r or (r.get("ms") is None and r.get("load") is None):
            return "✕"
        ping = digits(f"{r['ms']} ms") if r.get("ms") else "—"
        load = digits(f"{r['load'] / 1000:.1f} s") if r.get("load") else "—"
        return f"{ping} · {load}"

    @staticmethod
    def _color(r):
        sc = svc_score(r)
        if sc is None: return QColor(PAL["bad"])
        return QColor(PAL["ok"] if sc < 2500 else PAL["warn"] if sc < 6000 else "#fb7c3c")

    def _fill_row(self, nid, res, services):
        i = self.rows.get(nid)
        if i is None: return
        for c, sv in enumerate(services, 1):
            it = self.table.item(i, c)
            if sv in res:
                it.setText(self._fmt(res[sv])); it.setForeground(self._color(res[sv]))

    # ------------------------------------------------------------------ run
    def start(self):
        if self.running:
            self._cancel = True; return
        st = self.w.store.settings
        services = self._services()
        if not services: return
        if not os.path.isfile(st.core_path):
            return self.w.toast(tr("svc.nocore"), "warn", 5000)
        nodes = self._nodes()
        if not nodes:
            return self.w.toast(tr("svc.noservers"), "warn", 5000)
        if len(nodes) > 12:
            mins = max(1, math.ceil(len(nodes) / 3) * len(services) * 8 // 60)
            if QMessageBox.question(self, tr("svc.open"), tr("srv.speed.confirm", digits(len(nodes)), digits(mins))) != QMessageBox.Yes:
                return
        if self.w.testing or self.w.speeding: return
        self.w.speeding = True; self._cancel = False; self.running = True
        self.btn.setText(tr("svc.cancel")); self.prog.setValue(0); self.prog.setVisible(True)
        self._setup_table(nodes, services); self.res = {}; self._svcs = services
        while self.best_row.count():
            it = self.best_row.takeAt(0)
            wd = it.widget()
            if wd: wd.hide(); wd.setParent(None); wd.deleteLater()

        def go():
            self.w.run(service_test, st, nodes, services, cancel=lambda: self._cancel, on_done=self.on_done,
                       progress=self.on_progress, on_fail=self.failed)
        self.w.with_disconnect(go, "srv.speed.disconnect")

    def on_progress(self, x):
        nid, res, done, total = x
        self.res[nid] = res
        self._fill_row(nid, res, self._svcs)
        self.prog.setValue(int(done / max(1, total) * 1000)); self.status.setText(tr("svc.running", digits(done), digits(total)))

    def _end(self):
        self.running = False; self.w.speeding = False
        self.btn.setText(tr("svc.start")); self.prog.setVisible(False); self.w._job_end()

    def failed(self, e):
        self._end(); self.w.toast(e, "bad", 5000)

    def on_done(self, results):
        self._end()
        self.res = results
        services = self._svcs
        for nid, res in results.items():
            self.w.store.set_svc(nid, res); self._fill_row(nid, res, services)
        self.status.setText("")
        winners = {}
        for sv in services:
            c = [(svc_score(r.get(sv)), nid) for nid, r in results.items() if svc_score(r.get(sv)) is not None]
            if c: winners[sv] = min(c)[1]
        # overall: sum of scores, a failed service costs a heavy penalty
        overall = {nid: sum((svc_score(r.get(sv)) if svc_score(r.get(sv)) is not None else 20000) for sv in services)
                   for nid, r in results.items()}
        okn = [nid for nid in overall if any(svc_score(results[nid].get(sv)) is not None for sv in services)]
        best = min(okn, key=lambda n: overall[n]) if okn else None
        col = len(services) + 1
        for nid, i in self.rows.items():
            if nid not in results: continue
            for c, sv in enumerate(services, 1):
                if winners.get(sv) == nid:
                    it = self.table.item(i, c); it.setText("★ " + it.text())
            it = self.table.item(i, col); it.setText(digits(f"{overall[nid] / 1000:.1f}") + (" ★" if nid == best else ""))
        if not winners:
            return self.w.toast(tr("svc.none"), "warn", 5000)
        for sv, nid in winners.items():
            b = ibtn(tr("svc.use", tr("svc." + sv)), "star"); b.setToolTip(self.names.get(nid, ""))
            b.clicked.connect(lambda _=False, nid=nid: self._use(nid)); self.best_row.addWidget(b)
        self.best_row.addStretch(1)
        if best:
            b = ibtn(tr("svc.use.best"), "check", "primary"); b.setToolTip(self.names.get(best, ""))
            b.clicked.connect(lambda _=False: self._use(best)); self.best_row.addWidget(b)
        b = ibtn(tr("svc.use.row"), "check"); b.clicked.connect(self._use_row); self.best_row.addWidget(b)

    def _use(self, nid):
        self.w.choose(nid); self.w.toast(tr("svc.chosen", self.names.get(nid, nid)), "ok")

    def _use_row(self):
        r = self.table.currentRow()
        if r >= 0: self._use(self.table.item(r, 0).data(Qt.UserRole))

    def reject(self):
        self._cancel = True
        super().reject()
