import math, time
from PySide6.QtCore import Qt, QTimer, QRectF, QSize, QPointF
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QGridLayout
from ..i18n import tr, digits
from ..theme import PAL
from ..widgets import ibtn, card, label, page_header, StatTile, icon, hline, Toast
from .. import smart

STEPS = ["net", "dns", "ping", "frag", "mux", "final"]


class StepDot(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)
        self.state = "pending"; self.ph = 0.0
        self.t = QTimer(self, interval=40); self.t.timeout.connect(self._tick)

    def set_state(self, s):
        self.state = s
        self.t.start() if s == "run" else self.t.stop()
        self.update()

    def _tick(self):
        self.ph = (self.ph + 14) % 360; self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, 20, 20)
        if self.state == "run":
            p.setPen(QPen(QColor(PAL["surface3"]), 3)); p.drawEllipse(r)
            p.setPen(QPen(QColor(PAL["accent2"]), 3, Qt.SolidLine, Qt.RoundCap)); p.drawArc(r, int(-self.ph * 16), 100 * 16)
        elif self.state == "done":
            p.setPen(Qt.NoPen); p.setBrush(QColor(PAL["ok"])); p.drawEllipse(r)
            p.setPen(QPen(QColor("white"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([r.center() + QPointF(-4.5, 0.5), r.center() + QPointF(-1, 4), r.center() + QPointF(5, -3.5)])
        elif self.state == "skip":
            p.setPen(QPen(QColor(PAL["faint"]), 2.4, Qt.SolidLine, Qt.RoundCap)); p.drawLine(int(r.left() + 5), 13, int(r.right() - 5), 13)
        else:
            p.setPen(QPen(QColor(PAL["surface3"]), 2.4)); p.drawEllipse(r)


class SmartPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        self.result = None
        self.running = False
        self._cancel = False
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(12)
        v.addWidget(page_header(tr("sm.title"), tr("sm.sub")))
        sc = QScrollArea(); sc.setWidgetResizable(True); v.addWidget(sc, 1)
        inner = QWidget(); inner.setObjectName("page"); sc.setWidget(inner)
        col = QVBoxLayout(inner); col.setContentsMargins(0, 0, 6, 0); col.setSpacing(14)

        # hero
        hero = card(); hl = QHBoxLayout(hero); hl.setContentsMargins(24, 22, 24, 22); hl.setSpacing(18)
        pic = label(); pic.setPixmap(icon("wand", PAL["accent2"], 44)); hl.addWidget(pic)
        t = QVBoxLayout(); t.addWidget(label(tr("sm.title"), "h2")); self.lastrun = label("", "muted"); t.addWidget(self.lastrun)
        self.note = label("", "faint", wrap=True); t.addWidget(self.note); hl.addLayout(t, 1)
        self.btn = ibtn(tr("sm.start"), "wand", "primary"); self.btn.setMinimumHeight(44); self.btn.setMinimumWidth(190)
        self.btn.clicked.connect(self.start); hl.addWidget(self.btn)
        col.addWidget(hero)

        # steps
        self.steps_card = card(); sl = QVBoxLayout(self.steps_card); sl.setContentsMargins(22, 18, 22, 18); sl.setSpacing(10)
        self.dots, self.details = {}, {}
        for k in STEPS:
            r = QHBoxLayout(); d = StepDot(); r.addWidget(d); r.addWidget(label(tr("sm.step." + k)))
            r.addStretch(1); det = label("", "muted"); r.addWidget(det); sl.addLayout(r)
            self.dots[k], self.details[k] = d, det
        col.addWidget(self.steps_card)

        # results
        self.res_card = card(); rl = QVBoxLayout(self.res_card); rl.setContentsMargins(22, 18, 22, 18); rl.setSpacing(10)
        self.verdict = label("", "h2"); rl.addWidget(self.verdict)
        grid = QGridLayout(); grid.setSpacing(10)
        self.tiles = {"rtt": StatTile("clock", tr("sm.stat.rtt")), "jitter": StatTile("bolt", tr("sm.stat.jitter"), PAL["violet"]),
                      "loss": StatTile("block", tr("sm.stat.loss"), PAL["warn"]), "alive": StatTile("server", tr("sm.stat.alive"), PAL["ok"])}
        for i, tl in enumerate(self.tiles.values()): grid.addWidget(tl, 0, i)
        rl.addLayout(grid)
        rl.addWidget(hline())
        rl.addWidget(label(tr("sm.res.title"), "h2"))
        self.changes_col = QVBoxLayout(); self.changes_col.setSpacing(6); rl.addLayout(self.changes_col)
        self.apply_btn = ibtn(tr("sm.apply"), "check", "primary"); self.apply_btn.clicked.connect(self.apply)
        ar = QHBoxLayout(); ar.addStretch(1); ar.addWidget(self.apply_btn); rl.addLayout(ar)
        col.addWidget(self.res_card); col.addStretch(1)
        self.res_card.hide(); self.steps_card.hide()
        self.refresh()

    def refresh(self):
        lt = self.w.store.settings.last_tune
        self.lastrun.setText(tr("sm.lastrun", digits(time.strftime("%Y-%m-%d %H:%M", time.localtime(lt["time"])))) if lt.get("time") else "")
        import os
        self.note.setText("" if os.path.isfile(self.w.store.settings.core_path) else tr("sm.needcore"))

    # ---------------------------------------------------------------
    def start(self):
        if self.running:
            self._cancel = True; return
        if not self.w.store.nodes():
            return self.w.toast(tr("sm.nosub"), "warn")
        self.w.smart_prepare(self._go)

    def _go(self):
        self.running = True; self._cancel = False
        self.btn.setText(tr("common.cancel")); self.res_card.hide(); self.steps_card.show()
        for k in STEPS:
            self.dots[k].set_state("pending"); self.details[k].setText("")
        self.w.run(lambda progress: smart.run(self.w.store, lambda *a: progress(*a), lambda: self._cancel),
                   on_done=self.finished, progress=self.on_step, on_fail=self.failed)

    def on_step(self, x):
        key, status, detail = x
        if key not in self.dots: return
        self.dots[key].set_state({"start": "run", "done": "done", "skip": "skip"}[status])
        if detail:
            self.details[key].setText(tr("sm.q." + detail) if key == "net" and detail in ("excellent", "good", "poor", "bad", "offline") else digits(detail))

    def failed(self, e):
        self.running = False; self.btn.setText(tr("sm.start"))
        if "Cancelled" not in e and e: self.w.toast(e, "bad")

    def finished(self, res):
        self.running = False; self.btn.setText(tr("sm.start"))
        self.result = res
        s = res["stats"]
        q = s.get("quality", "bad")
        self.verdict.setText(tr("sm.q." + q))
        col = {"excellent": PAL["ok"], "good": PAL["ok"], "poor": PAL["warn"], "bad": PAL["bad"], "offline": PAL["bad"]}[q]
        self.verdict.setStyleSheet(f"color:{col}")
        f = lambda x, fmt: digits(fmt.format(x)) if x is not None else "—"
        self.tiles["rtt"].set(f(s.get("rtt"), "{:.0f} ms")); self.tiles["jitter"].set(f(s.get("jitter"), "{:.0f} ms"))
        self.tiles["loss"].set(f(None if s.get("loss") is None else s["loss"] * 100, "{:.1f}%"))
        self.tiles["alive"].set(digits(f"{s.get('alive', 0)} / {s.get('total', 0)}"))
        while self.changes_col.count():
            it = self.changes_col.takeAt(0)
            wd = it.widget()
            if wd: wd.hide(); wd.setParent(None); wd.deleteLater()
        if not res["changes"]:
            self.changes_col.addWidget(label(tr("sm.res.none"), "muted", wrap=True)); self.apply_btn.hide()
        else:
            self.apply_btn.show()
            for c in res["changes"]:
                self.changes_col.addWidget(self._change_row(c))
        self.res_card.show()
        self.w.store.settings.last_tune = {"time": res["time"]}; self.w.store.save(); self.refresh()

    def _fmt(self, key, val):
        if isinstance(val, bool): return tr("st.on") if val else tr("st.off")
        if isinstance(val, str):
            t = tr(f"opt.{key}.{val}")
            if t != f"opt.{key}.{val}": return t
        return digits(val)

    def _change_row(self, c):
        f = card("card2"); h = QHBoxLayout(f); h.setContentsMargins(14, 10, 14, 10); h.setSpacing(12)
        t = QVBoxLayout(); t.setSpacing(1)
        t.addWidget(label(tr("set." + c["key"])))
        t.addWidget(label(tr(c["reason"], *[digits(a) for a in c["args"]]), "faint", wrap=True))
        h.addLayout(t, 1)
        o = label(self._fmt(c["key"], c["old"]), "muted")
        n = label(self._fmt(c["key"], c["new"])); n.setStyleSheet(f"color:{PAL['accent2']};font-weight:700")
        h.addWidget(o); h.addWidget(label("→", "muted")); h.addWidget(n)
        return f

    def apply(self):
        if not self.result: return
        self.w.apply_tune({c["key"]: c["new"] for c in self.result["changes"]})
        self.apply_btn.hide()
        Toast.show(self.w, tr("sm.applied"), "ok")
