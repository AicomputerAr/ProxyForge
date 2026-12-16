"""Custom animated widgets (all vector-drawn, GPU-free, cheap to repaint)."""
import math
from collections import deque
from PySide6.QtCore import (Qt, QRectF, QPointF, QTimer, QPropertyAnimation, QEasingCurve, QVariantAnimation,
                            Signal, QByteArray, QSize, Property, QPoint, QParallelAnimationGroup)
from PySide6.QtGui import (QPainter, QColor, QPen, QBrush, QLinearGradient, QRadialGradient, QConicalGradient,
                           QPainterPath, QPixmap, QFont, QFontMetrics)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QWidget, QPushButton, QLabel, QHBoxLayout, QVBoxLayout, QFrame, QStackedWidget,
                               QGraphicsOpacityEffect, QAbstractButton, QSizePolicy, QApplication)
from .theme import PAL
from .i18n import tr, is_rtl

# ------------------------------------------------------------------ icons
_ICONS = {
 "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
 "server": '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
 "sub": '<path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1.2"/>',
 "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
 "wand": '<path d="M5 19L16 8"/><path d="M14 6l4 4"/><path d="M6 5v3M4.5 6.5h3M18 15v3M16.5 16.5h3"/>',
 "sliders": '<path d="M4 6h8M18 6h2M4 12h2M12 12h8M4 18h10M20 18h0"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
 "logs": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M13 15h4"/>',
 "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
 "plus": '<path d="M12 5v14M5 12h14"/>',
 "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
 "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
 "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/>',
 "refresh": '<path d="M20 11a8 8 0 0 0-14-4L4 9"/><path d="M4 4v5h5"/><path d="M4 13a8 8 0 0 0 14 4l2-2"/><path d="M20 20v-5h-5"/>',
 "star": '<path d="M12 3l2.8 6 6.2.7-4.7 4.3 1.4 6.5L12 17.2 6.3 20.5l1.4-6.5L3 9.7 9.2 9z"/>',
 "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
 "power": '<path d="M12 3v9"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/>',
 "block": '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
 "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
 "down": '<path d="M12 4v13M6 12l6 6 6-6"/>',
 "up": '<path d="M12 20V7M6 12l6-6 6 6"/>',
 "bolt": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
 "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 "download": '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
 "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
 "check": '<path d="M5 12l5 5 9-10"/>',
 "save": '<path d="M5 3h12l3 3v15H5z"/><path d="M8 3v6h8V3M8 21v-7h8v7"/>',
 "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
}
_cache: dict = {}


def icon(name: str, color: str | None = None, size: int = 20) -> QPixmap:
    color = color or PAL["text"]
    key = (name, color, size)
    if key in _cache:
        return _cache[key]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_ICONS[name]}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    _cache[key] = pm
    return pm


def clear_icon_cache():
    _cache.clear()


def ibtn(text: str, ico: str | None = None, obj: str = "", color: str | None = None) -> QPushButton:
    from PySide6.QtGui import QIcon
    b = QPushButton(text.replace("&", "&&"))
    if obj:
        b.setObjectName(obj)
    if ico:
        b.setIcon(QIcon(icon(ico, "#ffffff" if obj == "primary" else color or PAL["text"], 18)))
        b.setIconSize(QSize(18, 18))
    b.setCursor(Qt.PointingHandCursor)
    return b


def card(obj="card") -> QFrame:
    f = QFrame()
    f.setObjectName(obj)
    return f


def label(text="", obj="", wrap=False) -> QLabel:
    l = QLabel(text)
    if obj:
        l.setObjectName(obj)
    l.setWordWrap(wrap)
    return l


# ------------------------------------------------------------------ animated toggle
class Toggle(QAbstractButton):
    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self, duration=160, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set)
        self.toggled.connect(self._go)

    def _set(self, v):
        self._pos = v
        self.update()

    def _go(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on):
        super().setChecked(on)
        self._pos = 1.0 if on else 0.0
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        off, on = QColor(PAL["surface3"]), QColor(PAL["accent"])
        t = self._pos
        col = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t),
                     int(off.blue() + (on.blue() - off.blue()) * t))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(r, 12, 12)
        x = 3 + (self.width() - 24) * t        # knob always travels left→right (LTR control)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(x, 3, 18, 18))


# ------------------------------------------------------------------ help "?" popup
class HelpPopup(QFrame):
    _inst = None

    def __init__(self):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("popup")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        self.title = QLabel(); self.title.setObjectName("h2"); self.title.setWordWrap(True)
        self.body = QLabel(); self.body.setWordWrap(True); self.body.setMinimumWidth(280); self.body.setMaximumWidth(340)
        lay.addWidget(self.title); lay.addWidget(self.body)
        self.fx = QGraphicsOpacityEffect(self); self.setGraphicsEffect(self.fx)
        self.anim = QPropertyAnimation(self.fx, b"opacity", self, duration=140)

    @classmethod
    def show_for(cls, anchor: QWidget, title: str, text: str):
        if cls._inst is None:
            cls._inst = HelpPopup()
        w = cls._inst
        w.setLayoutDirection(QApplication.layoutDirection())
        w.title.setText(title); w.body.setText(text)
        w.adjustSize()
        g = anchor.mapToGlobal(QPoint(0, anchor.height() + 6))
        scr = anchor.screen().availableGeometry()
        x = min(max(scr.left() + 8, g.x() - w.width() // 2 + anchor.width() // 2), scr.right() - w.width() - 8)
        y = g.y() if g.y() + w.height() < scr.bottom() else anchor.mapToGlobal(QPoint(0, 0)).y() - w.height() - 6
        w.move(x, y)
        w.fx.setOpacity(0); w.show()
        w.anim.setStartValue(0.0); w.anim.setEndValue(1.0); w.anim.start()


class HelpButton(QPushButton):
    def __init__(self, title_key: str, help_key: str, parent=None):
        super().__init__("?", parent)
        self.setObjectName("help")
        self.setCursor(Qt.WhatsThisCursor)
        self.tk, self.hk = title_key, help_key
        self.setToolTip(tr("st.help"))
        self.clicked.connect(lambda: HelpPopup.show_for(self, tr(self.tk), tr(self.hk)))


class SettingRow(QWidget):
    """label  [?]  ········  control"""
    def __init__(self, key: str, control: QWidget, stretch_control=False):
        super().__init__()
        self.key = key
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(8)
        self.lab = QLabel(tr("set." + key))
        lay.addWidget(self.lab)
        lay.addWidget(HelpButton("set." + key, "help." + key))
        lay.addStretch(1)
        lay.addWidget(control, 3 if stretch_control else 0)
        self.control = control
        self.setProperty("search", (tr("set." + key) + " " + tr("help." + key)).lower())


# ------------------------------------------------------------------ connect button
class ConnectButton(QWidget):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(210, 210)
        self.setCursor(Qt.PointingHandCursor)
        self.state = "off"          # off | connecting | on
        self._phase = 0.0
        self._hover = 0.0
        self._timer = QTimer(self, interval=33)
        self._timer.timeout.connect(self._tick)
        self._hov = QVariantAnimation(self, duration=180)
        self._hov.valueChanged.connect(lambda v: (setattr(self, "_hover", v), self.update()))
        self.setAttribute(Qt.WA_Hover, True)

    def set_state(self, s):
        self.state = s
        if s == "off":
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start()
        self.update()

    def _tick(self):
        if self.isVisible():
            self._phase = (self._phase + (0.045 if self.state == "connecting" else 0.02)) % (2 * math.pi)
            self.update()

    def enterEvent(self, e):
        self._hov.stop(); self._hov.setStartValue(self._hover); self._hov.setEndValue(1.0); self._hov.start()

    def leaveEvent(self, e):
        self._hov.stop(); self._hov.setStartValue(self._hover); self._hov.setEndValue(0.0); self._hov.start()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        base = {"off": PAL["faint"], "connecting": PAL["accent"], "on": PAL["ok"]}[self.state]
        # pulsing halo
        pulse = (math.sin(self._phase) + 1) / 2 if self.state != "off" else 0.15 + 0.2 * self._hover
        rad = 98 + 5 * pulse
        g = QRadialGradient(c, rad)
        col = QColor(base); col.setAlphaF(0.30 + 0.20 * pulse)
        g.setColorAt(0.55, col); col2 = QColor(base); col2.setAlpha(0); g.setColorAt(1.0, col2)
        p.setPen(Qt.NoPen); p.setBrush(g); p.drawEllipse(c, rad, rad)
        # ring
        ring = QRectF(c.x() - 80, c.y() - 80, 160, 160)
        if self.state == "connecting":
            cg = QConicalGradient(c, -math.degrees(self._phase) * 2)
            cg.setColorAt(0.0, QColor(PAL["accent2"])); cg.setColorAt(0.6, QColor(PAL["violet"]))
            cg.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(QPen(QBrush(cg), 6, Qt.SolidLine, Qt.RoundCap))
        else:
            p.setPen(QPen(QColor(base), 3 if self.state == "off" else 5))
        p.setBrush(Qt.NoBrush); p.drawEllipse(ring)
        # face
        face = QRectF(c.x() - 68, c.y() - 68, 136, 136)
        fg = QLinearGradient(face.topLeft(), face.bottomRight())
        if self.state == "on":
            fg.setColorAt(0, QColor("#2dd36f")); fg.setColorAt(1, QColor("#0f9d58"))
        elif self.state == "connecting":
            fg.setColorAt(0, QColor(PAL["accent"])); fg.setColorAt(1, QColor(PAL["violet"]))
        else:
            fg.setColorAt(0, QColor(PAL["surface3"])); fg.setColorAt(1, QColor(PAL["surface2"]))
        p.setPen(Qt.NoPen); p.setBrush(fg)
        s = 1.0 + 0.03 * self._hover
        p.save(); p.translate(c); p.scale(s, s); p.translate(-c)
        p.drawEllipse(face)
        # power glyph
        ic = QColor("white") if self.state != "off" else QColor(PAL["muted"])
        p.setPen(QPen(ic, 7, Qt.SolidLine, Qt.RoundCap)); p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(c.x() - 24, c.y() - 22, 48, 48), 125 * 16, -290 * 16)
        p.drawLine(QPointF(c.x(), c.y() - 30), QPointF(c.x(), c.y() - 2))
        p.restore()


# ------------------------------------------------------------------ live traffic chart
class TrafficChart(QWidget):
    N = 60

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(140)
        self.down = deque([0.0] * self.N, maxlen=self.N)
        self.up = deque([0.0] * self.N, maxlen=self.N)
        self._max = 1.0
        self._shift = 0.0
        self._anim = QVariantAnimation(self, duration=950, startValue=1.0, endValue=0.0)
        self._anim.valueChanged.connect(lambda v: (setattr(self, "_shift", v), self.update()))

    def push(self, up, down):
        self.up.append(float(up)); self.down.append(float(down))
        self._anim.stop(); self._anim.start()
        self._max = max(self._max * 0.9, max(self.down), max(self.up), 50_000.0)

    def reset(self):
        for d in (self.down, self.up):
            d.extend([0.0] * self.N)
        self._max = 1.0
        self.update()

    def _path(self, data, w, h):
        step = w / (self.N - 2)
        pts = [QPointF((i - self._shift) * step, h - (v / self._max) * (h - 10) - 2) for i, v in enumerate(list(data)[1:], 0)]
        path = QPainterPath(pts[0])
        for a, b in zip(pts, pts[1:]):
            mx = (a.x() + b.x()) / 2
            path.cubicTo(mx, a.y(), mx, b.y(), b.x(), b.y())
        return path, pts

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(PAL["border"]), 1, Qt.DotLine))
        for i in range(1, 4):
            y = h * i / 4; p.drawLine(0, int(y), w, int(y))
        for data, c1, c2 in ((self.up, PAL["violet"], PAL["violet"]), (self.down, PAL["accent2"], PAL["accent"])):
            path, pts = self._path(data, w, h)
            fill = QPainterPath(path); fill.lineTo(pts[-1].x(), h); fill.lineTo(pts[0].x(), h); fill.closeSubpath()
            g = QLinearGradient(0, 0, 0, h)
            a = QColor(c1); a.setAlphaF(0.38); b = QColor(c1); b.setAlpha(0)
            g.setColorAt(0, a); g.setColorAt(1, b)
            p.setPen(Qt.NoPen); p.setBrush(g); p.drawPath(fill)
            lg = QLinearGradient(0, 0, w, 0); lg.setColorAt(0, QColor(c2)); lg.setColorAt(1, QColor(c1))
            p.setPen(QPen(QBrush(lg), 2.2)); p.setBrush(Qt.NoBrush); p.drawPath(path)


# ------------------------------------------------------------------ ring gauge
class RingGauge(QWidget):
    def __init__(self, size=84, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._v = 0.0
        self._target = 0.0
        self.text = ""
        self.color = PAL["accent"]
        self._anim = QVariantAnimation(self, duration=700, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(lambda v: (setattr(self, "_v", v), self.update()))

    def set_value(self, frac: float, text: str, color: str | None = None):
        self.text, self.color = text, color or self.color
        frac = max(0.0, min(1.0, frac))
        self._anim.stop(); self._anim.setStartValue(self._v); self._anim.setEndValue(frac); self._anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(7, 7, self.width() - 14, self.height() - 14)
        p.setPen(QPen(QColor(PAL["surface3"]), 7)); p.drawEllipse(r)
        p.setPen(QPen(QColor(self.color), 7, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 90 * 16, int(-self._v * 360 * 16))
        p.setPen(QColor(PAL["text"]))
        f = p.font(); f.setBold(True); f.setPointSizeF(10.5); p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, self.text)


# ------------------------------------------------------------------ stat tile
class StatTile(QFrame):
    def __init__(self, ico: str, title: str, color: str | None = None):
        super().__init__()
        self.setObjectName("card2")
        self.ico, self.color = ico, color
        lay = QHBoxLayout(self); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(8)
        self.pic = QLabel(); self.pic.setFixedSize(30, 30); self.pic.setAlignment(Qt.AlignCenter)
        col = QVBoxLayout(); col.setSpacing(0)
        self.t = QLabel(title); self.t.setObjectName("faint")
        self.v = QLabel("—"); self.v.setObjectName("h2"); self.v.setStyleSheet("font-size:13px")
        col.addWidget(self.t); col.addWidget(self.v)
        lay.addWidget(self.pic); lay.addLayout(col, 1)
        self.restyle()

    def restyle(self):
        c = self.color or PAL["accent"]
        self.pic.setPixmap(icon(self.ico, c, 20))
        bg = QColor(c); bg.setAlphaF(0.14)
        self.pic.setStyleSheet(f"background: rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()}); border-radius: 10px;")

    def set(self, text, color=None):
        self.v.setText(text)
        self.v.setStyleSheet("font-size:13px;" + (f"color:{color}" if color else ""))


# ------------------------------------------------------------------ nav bar with sliding indicator
class NavBar(QFrame):
    changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(232)
        self.items: list[tuple[str, str, QPushButton]] = []
        self.cur = 0
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(12, 12, 12, 12)
        self._lay.setSpacing(4)
        self.ind = QFrame(self); self.ind.setObjectName("ind")
        self.ind.lower()
        self.anim = QPropertyAnimation(self.ind, b"geometry", self, duration=220)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)

    def header(self, w: QWidget):
        self._lay.addWidget(w)

    def add(self, key: str, ico: str, text_key: str):
        b = QPushButton()
        b.setCheckable(True); b.setCursor(Qt.PointingHandCursor); b.setFixedHeight(44)
        b.setProperty("ico", ico); b.setProperty("tk", text_key)
        i = len(self.items)
        b.clicked.connect(lambda _=False, i=i: self.select(i))
        self.items.append((key, ico, b))
        self._lay.addWidget(b)
        self._paint_btn(b, False)

    def finish(self):
        self._lay.addStretch(1)

    def _paint_btn(self, b, active):
        from PySide6.QtGui import QIcon
        col = PAL["text"] if active else PAL["muted"]
        b.setText("  " + tr(b.property("tk")).replace("&", "&&"))
        b.setIcon(QIcon(icon(b.property("ico"), PAL["accent2"] if active else PAL["muted"], 20)))
        b.setIconSize(QSize(20, 20))
        b.setStyleSheet(f"QPushButton{{background:transparent;border:none;border-radius:12px;text-align:{'right' if is_rtl() else 'left'};"
                        f"padding:0 14px;color:{col};font-weight:{600 if active else 500};}}"
                        f"QPushButton:hover{{background:{PAL['hover']};}}")

    def retheme(self):
        self.ind.setStyleSheet(f"background:{PAL['sel']};border-radius:12px;border:1px solid {PAL['border']};")
        for i, (_, _, b) in enumerate(self.items):
            self._paint_btn(b, i == self.cur); b.setChecked(i == self.cur)
        self._place(False)

    def _place(self, animate=True):
        if not self.items:
            return
        b = self.items[self.cur][2]
        g = b.geometry()
        if animate and self.ind.isVisible():
            self.anim.stop(); self.anim.setStartValue(self.ind.geometry()); self.anim.setEndValue(g); self.anim.start()
        else:
            self.ind.setGeometry(g)
        self.ind.show(); self.ind.lower()

    def select(self, i, emit=True):
        self.cur = i
        for j, (_, _, b) in enumerate(self.items):
            b.setChecked(j == i); self._paint_btn(b, j == i)
        self._place(True)
        if emit:
            self.changed.emit(i)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, lambda: self._place(False))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self._place(False))


# ------------------------------------------------------------------ fade stack
class FadeStack(QStackedWidget):
    def setCurrentIndex(self, i):
        if i == self.currentIndex() or not self.isVisible():
            return super().setCurrentIndex(i)
        super().setCurrentIndex(i)
        w = self.currentWidget()
        fx = QGraphicsOpacityEffect(w); w.setGraphicsEffect(fx)
        a = QPropertyAnimation(fx, b"opacity", w, duration=200)
        a.setStartValue(0.0); a.setEndValue(1.0); a.setEasingCurve(QEasingCurve.OutCubic)
        a.finished.connect(lambda w=w: w.setGraphicsEffect(None))
        a.start(QPropertyAnimation.DeleteWhenStopped)


# ------------------------------------------------------------------ toast
class Toast:
    @staticmethod
    def show(parent: QWidget, text: str, kind="info", ms=2800):
        l = QLabel(text, parent)
        l.setObjectName("toast")
        edge = {"ok": PAL["ok"], "bad": PAL["bad"], "warn": PAL["warn"]}.get(kind, PAL["accent"])
        l.setStyleSheet(f"QLabel#toast{{border-{'right' if is_rtl() else 'left'}:4px solid {edge};}}")
        l.adjustSize()
        l.setMaximumWidth(max(300, parent.width() - 80)); l.setWordWrap(True); l.adjustSize()
        x = (parent.width() - l.width()) // 2
        y1 = parent.height() - l.height() - 26
        fx = QGraphicsOpacityEffect(l); l.setGraphicsEffect(fx)
        l.move(x, y1 + 24); l.show(); l.raise_()
        g = QParallelAnimationGroup(l)
        a = QPropertyAnimation(fx, b"opacity", l, duration=220); a.setStartValue(0.0); a.setEndValue(1.0)
        b = QPropertyAnimation(l, b"pos", l, duration=260); b.setStartValue(QPoint(x, y1 + 24)); b.setEndValue(QPoint(x, y1))
        b.setEasingCurve(QEasingCurve.OutCubic)
        g.addAnimation(a); g.addAnimation(b); g.start()

        def out():
            o = QPropertyAnimation(fx, b"opacity", l, duration=260)
            o.setStartValue(1.0); o.setEndValue(0.0); o.finished.connect(l.deleteLater); o.start()
            l._o = o
        QTimer.singleShot(ms, out)
        l._g = g


# ------------------------------------------------------------------ misc
def hline() -> QFrame:
    f = QFrame(); f.setObjectName("line"); f.setFrameShape(QFrame.HLine); return f


def page_header(title: str, sub: str = "") -> QWidget:
    w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(2)
    v.addWidget(label(title, "h1"))
    if sub:
        v.addWidget(label(sub, "muted", wrap=True))
    return w
