from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QTimer, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QIcon
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QTableView, QHeaderView,
                               QAbstractItemView, QStyledItemDelegate, QMenu, QApplication, QProgressBar, QLabel, QComboBox)
from ..i18n import tr, digits
from ..theme import PAL, ping_color
from ..widgets import ibtn, icon, page_header, label

COLS = ["srv.col.name", "srv.col.proto", "srv.col.server", "srv.col.tcp", "srv.col.real", "srv.col.speed", "srv.col.fails", "srv.col.sub"]
TIPS = {3: "srv.tip.tcp", 4: "srv.tip.real", 5: "srv.tip.speed"}


class NodeModel(QAbstractTableModel):
    def __init__(self, win):
        super().__init__()
        self.w = win
        self.rows: list = []
        self.live_tcp: dict = {}
        self.live_real: dict = {}
        self.live_speed: dict = {}
        self.q, self.flt, self.sub_id = "", "all", None
        self.sort_col, self.sort_order = 4, Qt.AscendingOrder

    def rebuild(self):
        st = self.w.store
        q = self.q.lower()
        out = []
        for n in st.nodes(include_hidden=True):
            h = st.h(n.id)
            hidden = bool(h.get("hidden"))
            ping = self.store_best(n.id)
            if self.flt == "hidden":
                if not hidden: continue
            elif hidden:
                continue
            if self.flt == "alive" and not (ping and ping > 0): continue
            if self.flt == "dead" and not (ping is None and h.get("fails", 0) > 0): continue
            if self.sub_id and n.sub_id != self.sub_id: continue
            if q and q not in f"{n.name} {n.server} {n.proto}".lower(): continue
            out.append(n)
        self.beginResetModel()
        self.rows = out
        self._sort()
        self.endResetModel()

    def store_best(self, nid):
        return self.w.store.best_ms(nid)

    def _key(self, n):
        st = self.w.store
        h = st.h(n.id)
        c = self.sort_col
        if c == 0: return n.name.lower()
        if c == 1: return n.proto
        if c == 2: return n.server
        if c == 3:
            p = self.ping_of(n)
            return (p is None or p <= 0, p or 0)
        if c == 4:                       # "best" order: verified-through-proxy first, then TCP
            r, p = self.real_of(n), self.ping_of(n)
            return (not (r and r > 0), r or 0, not (p and p > 0), p or 0)
        if c == 5:
            sp = self.speed_of(n)
            return (sp is None, -(sp or 0))
        if c == 6: return h.get("fails", 0)
        return self.sub_label(n.sub_id)

    def _sort(self):
        self.rows.sort(key=self._key, reverse=self.sort_order == Qt.DescendingOrder)

    def sort(self, col, order=Qt.AscendingOrder):
        self.sort_col, self.sort_order = col, order
        self.beginResetModel(); self._sort(); self.endResetModel()

    def touch_pings(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 3), self.index(len(self.rows) - 1, 6))

    def rowCount(self, p=QModelIndex()): return 0 if p.isValid() else len(self.rows)
    def columnCount(self, p=QModelIndex()): return len(COLS)

    def headerData(self, s, o, role=Qt.DisplayRole):
        if o == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(COLS[s])
        if o == Qt.Horizontal and role == Qt.ToolTipRole and s in TIPS:
            return tr(TIPS[s])

    def sub_label(self, sid):
        sb = next((x for x in self.w.store.subs if x["id"] == sid), None)
        return tr("sub.builtin.name") if sb and sb.get("builtin") else (sb["name"] if sb else "?")

    def ping_of(self, n):
        return self.live_tcp[n.id] if n.id in self.live_tcp else self.w.store.h(n.id).get("ping")

    def real_of(self, n):
        return self.live_real[n.id] if n.id in self.live_real else self.w.store.h(n.id).get("real")

    def speed_of(self, n):
        return self.live_speed[n.id] if n.id in self.live_speed else self.w.store.h(n.id).get("speed")

    def data(self, idx, role=Qt.DisplayRole):
        n = self.rows[idx.row()]
        c = idx.column()
        st = self.w.store
        h = st.h(n.id)
        if role == Qt.UserRole:
            return n.id
        if role == Qt.TextAlignmentRole and c >= 3 and c <= 6:
            return int(Qt.AlignCenter)
        if role == Qt.DisplayRole:
            if c == 0: return ("● " if st.settings.selected == n.id else "") + n.name
            if c == 1: return n.proto.upper() + (" · UDP" if n.udp else "")
            if c == 2: return f"{n.server}:{n.port}"
            if c == 3:
                p = self.ping_of(n)
                if p == -1: return "UDP"
                if p: return digits(f"{p} ms")
                return "✕" if h.get("fails") or n.id in self.live_tcp else "—"
            if c == 4:
                r = self.real_of(n)
                if r: return digits(f"{r} ms")
                return "✕" if (n.id in self.live_real or (self.ping_of(n) or 0) > 0 and h.get("fails")) else "—"
            if c == 5:
                sp = self.speed_of(n)
                return digits(f"{sp:.1f} Mbps") if sp else ("✕" if n.id in self.live_speed else "—")
            if c == 6: return digits(h.get("fails", 0))
            if c == 7: return self.sub_label(n.sub_id)
        if role == Qt.ForegroundRole:
            if c == 0 and st.settings.selected == n.id: return QColor(PAL["accent2"])
            if c == 3:
                p = self.ping_of(n)
                return QColor(ping_color(p if p and p > 0 else None) if p != -1 else PAL["muted"])
            if c == 4:
                r = self.real_of(n)
                return QColor(ping_color(r if r and r > 0 else None))
            if c == 5:
                sp = self.speed_of(n)
                return QColor(PAL["ok"] if sp and sp >= 20 else PAL["warn"] if sp and sp >= 5 else PAL["faint"] if not sp else "#fb7c3c")
            if c in (1, 2, 7): return QColor(PAL["muted"])
            if c == 6 and h.get("fails"): return QColor(PAL["bad"])
        if role == Qt.UserRole + 1 and c in (3, 4):
            return self.ping_of(n) if c == 3 else self.real_of(n)


class PingDelegate(QStyledItemDelegate):
    def paint(self, p: QPainter, opt, idx):
        super().paint(p, opt, idx)
        ms = idx.data(Qt.UserRole + 1)
        if ms and ms > 0:
            p.save(); p.setRenderHint(QPainter.Antialiasing)
            r = opt.rect
            w = r.width() - 24
            frac = max(0.06, 1 - min(ms, 1200) / 1200)
            bar = QRectF(r.left() + 12, r.bottom() - 7, w * frac, 3)
            p.setPen(Qt.NoPen); p.setBrush(QColor(ping_color(ms))); p.drawRoundedRect(bar, 1.5, 1.5)
            p.restore()


class ServersPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(12)
        v.addWidget(page_header(tr("nav.servers")))
        top = QHBoxLayout(); top.setSpacing(8)
        self.search = QLineEdit(); self.search.setPlaceholderText(tr("srv.search")); self.search.setClearButtonEnabled(True)
        self.search.addAction(QIcon(icon("search", PAL["muted"], 16)), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self._filter_changed)
        top.addWidget(self.search, 1)
        self.subsel = QComboBox(); self.subsel.setMinimumWidth(190)
        self.subsel.currentIndexChanged.connect(self._sub_changed); top.addWidget(self.subsel)
        self.chips = {}
        for k, t in (("all", "srv.all"), ("alive", "srv.alive"), ("dead", "srv.dead"), ("hidden", "srv.hidden")):
            b = QPushButton(tr(t)); b.setObjectName("chip"); b.setCheckable(True); b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self._chip(k)); top.addWidget(b); self.chips[k] = b
        self.chips["all"].setChecked(True)
        v.addLayout(top)
        bar = QHBoxLayout(); bar.setSpacing(8)
        self.b_test = ibtn(tr("srv.testall"), "bolt", "primary"); self.b_test.clicked.connect(self.w.test_all)
        self.b_sel = ibtn(tr("srv.testsel"), "refresh"); self.b_sel.clicked.connect(lambda: self.w.test_ids(self.selected_ids()))
        self.b_best = ibtn(tr("srv.best"), "star"); self.b_best.clicked.connect(self.w.select_best)
        self.b_speed = ibtn(tr("srv.speedtest"), "down"); self.b_speed.clicked.connect(self._speed_clicked)
        self.b_unhide = ibtn(tr("srv.unhide"), "eye"); self.b_unhide.clicked.connect(self.w.unhide_all)
        self.b_svc = ibtn(tr("svc.open"), "globe"); self.b_svc.clicked.connect(self.w.open_service_test)
        for b in (self.b_test, self.b_sel, self.b_speed, self.b_svc, self.b_best, self.b_unhide): bar.addWidget(b)
        bar.addStretch(1)
        self.info = label("", "muted"); bar.addWidget(self.info)
        v.addLayout(bar)
        self.prog = QProgressBar(); self.prog.setRange(0, 1000); self.prog.setVisible(False); v.addWidget(self.prog)
        self.model = NodeModel(win)
        self.table = QTableView(); self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setShowGrid(False); self.table.setWordWrap(False)
        self.table.setItemDelegateForColumn(3, PingDelegate(self.table)); self.table.setItemDelegateForColumn(4, PingDelegate(self.table))
        hh = self.table.horizontalHeader(); hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for c, wd in ((1, 100), (2, 200), (3, 100), (4, 110), (5, 110), (6, 70), (7, 140)):
            hh.setSectionResizeMode(c, QHeaderView.Interactive); self.table.setColumnWidth(c, wd)
        hh.setSortIndicatorShown(True); hh.setSortIndicator(4, Qt.AscendingOrder)
        hh.sortIndicatorChanged.connect(lambda c, o: self.model.sort(c, o))
        hh.setStretchLastSection(False)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.menu)
        self.table.doubleClicked.connect(lambda: self.w.choose(self.current_id()))
        v.addWidget(self.table, 1)
        self.empty = label(tr("srv.empty"), "muted"); self.empty.setAlignment(Qt.AlignCenter); v.addWidget(self.empty)
        # live repaint timer while testing (throttled)
        self.timer = QTimer(self, interval=200); self.timer.timeout.connect(self._live)

    def _chip(self, k):
        for kk, b in self.chips.items(): b.setChecked(kk == k)
        self.model.flt = k; self.refresh()

    def _sub_changed(self, _=0):
        self.model.sub_id = self.subsel.currentData(); self.refresh(_combo=False)

    def _fill_subs(self):
        cur = self.model.sub_id
        self.subsel.blockSignals(True); self.subsel.clear()
        self.subsel.addItem(tr("srv.allsubs"), None)
        for sb in self.w.store.subs:
            if sb.get("enabled", True):
                self.subsel.addItem(tr("sub.builtin.name") if sb.get("builtin") else sb["name"], sb["id"])
        i = self.subsel.findData(cur)
        self.subsel.setCurrentIndex(max(0, i)); self.model.sub_id = self.subsel.currentData()
        self.subsel.blockSignals(False)

    def _filter_changed(self, t):
        self.model.q = t; self.refresh()

    def current_id(self):
        i = self.table.currentIndex()
        return self.model.rows[i.row()].id if i.isValid() else None

    def selected_ids(self):
        ids = [self.model.rows[i.row()].id for i in self.table.selectionModel().selectedRows()]
        return ids or [n.id for n in self.model.rows]

    def refresh(self, _combo=True):
        if _combo: self._fill_subs()
        self.model.rebuild()
        st = self.w.store
        total = len(st.nodes()); hidden = total - len(st.nodes(False))
        self.info.setText(tr("srv.info", digits(len(self.model.rows)), digits(total), digits(hidden)))
        self.table.setVisible(total > 0); self.empty.setVisible(total == 0)

    # ---- live test display
    def test_started(self):
        self.model.live_tcp, self.model.live_real = {}, {}
        self.prog.setValue(0); self.prog.setVisible(True); self.timer.start()

    def test_progress(self, stage, done, total):
        self.prog.setValue(int(done / max(1, total) * 1000))
        self.info.setText(tr("srv.testing." + stage, digits(done), digits(total)))

    def test_finished(self):
        self.timer.stop(); self.prog.setVisible(False)
        self.model.live_tcp, self.model.live_real = {}, {}; self.refresh()

    def _speed_clicked(self):
        if self.w.speeding:
            self.w.speed_cancel()
        else:
            sel = [self.model.rows[i.row()].id for i in self.table.selectionModel().selectedRows()]
            m = QMenu(self)
            a = m.addAction(tr("srv.speed.scope.sel"), lambda: self.w.speed_test_ids(sel, "sel"))
            a.setEnabled(bool(sel))
            m.addAction(tr("srv.speed.scope.top", digits(self.w.store.settings.speed_top_n)), lambda: self.w.speed_test_ids(None, "top"))
            m.addAction(tr("srv.speed.scope.all"), lambda: self.w.speed_test_ids(None, "all"))
            m.exec(self.b_speed.mapToGlobal(self.b_speed.rect().bottomLeft()))

    def speed_started(self):
        self.model.live_speed = {}; self.b_speed.setText(tr("srv.speedcancel")); self.prog.setValue(0); self.prog.setVisible(True)
        self.timer.start()

    def speed_progress(self, done, total):
        self.prog.setValue(int(done / max(1, total) * 1000)); self.info.setText(tr("srv.speed.running", digits(done), digits(total)))

    def speed_finished(self):
        self.timer.stop(); self.prog.setVisible(False); self.b_speed.setText(tr("srv.speedtest"))
        self.model.live_speed = {}; self.refresh()

    def _live(self):
        self.model.touch_pings()

    def menu(self, pos):
        ids = self.selected_ids()
        if not self.table.selectionModel().selectedRows():
            return
        m = QMenu(self)
        m.addAction(QIcon(icon("check", PAL["text"], 16)), tr("srv.connect"), lambda: self.w.choose(ids[0]))
        m.addAction(QIcon(icon("bolt", PAL["text"], 16)), tr("srv.testsel"), lambda: self.w.test_ids(ids))
        m.addAction(QIcon(icon("down", PAL["text"], 16)), tr("srv.speedtest"), lambda: self.w.speed_test_ids(ids, "sel"))
        m.addAction(QIcon(icon("copy", PAL["text"], 16)), tr("srv.copy"), lambda: QApplication.clipboard().setText(
            "\n".join(n.link for n in self.w.store.nodes() if n.id in set(ids))))
        m.addSeparator()
        m.addAction(QIcon(icon("trash", PAL["bad"], 16)), tr("srv.delete"),
                    lambda: (self.w.store.delete_nodes(ids), self.w.refresh_all()))
        m.exec(self.table.viewport().mapToGlobal(pos))

    def retranslate(self):
        pass
