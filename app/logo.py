"""Logo rendering helpers (SVG -> QPixmap / QIcon)."""
from PySide6.QtCore import Qt, QByteArray, QRectF
from PySide6.QtGui import QPixmap, QPainter, QIcon, QColor, QBrush, QPen
from PySide6.QtSvg import QSvgRenderer
from .utils import asset_path

_renderer = None


def renderer() -> QSvgRenderer:
    global _renderer
    if _renderer is None:
        _renderer = QSvgRenderer(str(asset_path("logo.svg")))
    return _renderer


def pixmap(size: int = 128) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    renderer().render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def app_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(pixmap(s))
    return ic


def tray_icon(state: str) -> QIcon:
    """state: off | connecting | on  -> logo with a colored status dot."""
    col = {"on": "#22c55e", "connecting": "#f59e0b"}.get(state, "#64748b")
    pm = pixmap(64)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor(col)))
    p.setPen(QPen(QColor("#0b1020"), 3))
    p.drawEllipse(36, 36, 26, 26)
    p.end()
    return QIcon(pm)
