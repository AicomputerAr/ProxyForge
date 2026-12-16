"""Design tokens + global stylesheet (dark / light)."""
from PySide6.QtGui import QColor

DARK = {
    "bg": "#0a0e18", "bg2": "#0e1424", "surface": "#121a2c", "surface2": "#18223a", "surface3": "#1f2b48",
    "border": "#232e4a", "text": "#e9edf8", "muted": "#8a95b5", "faint": "#5b6685",
    "accent": "#4f7dff", "accent2": "#22d3ee", "violet": "#8b5cf6",
    "ok": "#22c55e", "warn": "#f59e0b", "bad": "#ef4444", "sel": "#1c2a52", "hover": "#1a2440",
}
LIGHT = {
    "bg": "#f2f5fc", "bg2": "#e9eefa", "surface": "#ffffff", "surface2": "#f1f4fb", "surface3": "#e4e9f6",
    "border": "#d9e0f0", "text": "#121a30", "muted": "#66728f", "faint": "#98a2bc",
    "accent": "#3b6cf5", "accent2": "#0ea5c6", "violet": "#7c4ee6",
    "ok": "#16a34a", "warn": "#d97706", "bad": "#dc2626", "sel": "#dbe5ff", "hover": "#e8eefc",
}


class _Pal(dict):
    def __getattr__(self, k):
        return self[k]

    def qc(self, k, alpha: float = 1.0) -> QColor:
        c = QColor(self[k])
        c.setAlphaF(alpha)
        return c


PAL = _Pal(DARK)
NAME = "dark"
FONT = "Vazirmatn"

QSS = """
* { font-family: "@font", "Segoe UI", Tahoma; font-size: 13px; outline: 0; }
QMainWindow, QDialog { background: @bg; }
QWidget { color: @text; }
QWidget#page, QWidget#root { background: transparent; }
QLabel { background: transparent; }
QLabel#h1 { font-size: 22px; font-weight: 700; }
QLabel#h2 { font-size: 15px; font-weight: 600; }
QLabel#muted { color: @muted; }
QLabel#faint { color: @faint; font-size: 12px; }
QFrame#card { background: @surface; border: 1px solid @border; border-radius: 16px; }
QFrame#card2 { background: @surface2; border: 1px solid @border; border-radius: 12px; }
QFrame#line { background: @border; max-height: 1px; min-height: 1px; border: none; }
QToolTip { background: @surface3; color: @text; border: 1px solid @border; padding: 6px 8px; border-radius: 6px; }

QPushButton { background: @surface2; border: 1px solid @border; border-radius: 10px; padding: 8px 16px; font-weight: 500; }
QPushButton:hover { background: @hover; border-color: @accent; }
QPushButton:pressed { background: @sel; }
QPushButton:disabled { color: @faint; border-color: @border; background: @surface; }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @accent, stop:1 @violet); border: none; color: white; font-weight: 600; }
QPushButton#primary:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 @accent2, stop:1 @accent); }
QPushButton#primary:disabled { background: @surface3; color: @faint; }
QPushButton#ghost { background: transparent; border: 1px solid transparent; }
QPushButton#ghost:hover { background: @hover; border-color: @border; }
QPushButton#danger { background: transparent; border: 1px solid @bad; color: @bad; }
QPushButton#danger:hover { background: @bad; color: white; }
QPushButton#chip { background: @surface2; border: 1px solid @border; border-radius: 14px; padding: 5px 14px; color: @muted; }
QPushButton#chip:checked { background: @sel; border-color: @accent; color: @text; }
QPushButton#help { background: @surface3; color: @muted; border: none; border-radius: 10px; padding: 0; font-weight: 700; font-size: 12px; min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; }
QPushButton#help:hover { background: @accent; color: white; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
  background: @bg2; border: 1px solid @border; border-radius: 10px; padding: 7px 10px; selection-background-color: @accent; selection-color: white; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: @accent; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0; border: none; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url("@chev"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: @surface2; border: 1px solid @border; border-radius: 8px; padding: 4px; selection-background-color: @sel; selection-color: @text; outline: 0; }
QPlainTextEdit#logview { font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px; background: @bg2; border-radius: 12px; }

QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: @surface3; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: @faint; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: @surface3; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QTableView { background: transparent; border: none; gridline-color: transparent; alternate-background-color: transparent; selection-background-color: @sel; selection-color: @text; }
QTableView::item { padding: 6px 10px; border-bottom: 1px solid @border; }
QTableView::item:hover { background: @hover; }
QTableView::item:selected { background: @sel; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: @muted; border: none; border-bottom: 1px solid @border; padding: 8px 10px; font-weight: 600; }
QTableCornerButton::section { background: transparent; border: none; }

QMenu { background: @surface2; border: 1px solid @border; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 8px 22px; border-radius: 6px; }
QMenu::item:selected { background: @sel; }
QMenu::separator { height: 1px; background: @border; margin: 4px 8px; }

QProgressBar { background: @surface3; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { border-radius: 4px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 @accent2, stop:1 @accent); }

QListWidget { background: @bg2; border: 1px solid @border; border-radius: 12px; padding: 4px; }
QListWidget::item { padding: 8px 10px; border-radius: 8px; }
QListWidget::item:selected { background: @sel; color: @text; }
QListWidget::item:hover { background: @hover; }

QFrame#sidebar { background: @bg2; border: none; border-right: 1px solid @border; }
QFrame#popup { background: @surface2; border: 1px solid @accent; border-radius: 12px; }
QLabel#toast { background: @surface3; border: 1px solid @border; border-radius: 12px; padding: 10px 18px; }
"""


def _chevron() -> str:
    from PySide6.QtGui import QPixmap, QPainter, QPen
    from PySide6.QtCore import Qt as _Qt, QPointF
    from .utils import data_dir
    p = data_dir() / f"chev_{NAME}.png"
    pm = QPixmap(24, 24); pm.fill(_Qt.transparent)
    q = QPainter(pm); q.setRenderHint(QPainter.Antialiasing)
    q.setPen(QPen(QColor(PAL["muted"]), 3, _Qt.SolidLine, _Qt.RoundCap, _Qt.RoundJoin))
    q.drawPolyline([QPointF(6, 9), QPointF(12, 15), QPointF(18, 9)]); q.end()
    pm.save(str(p), "PNG")
    return str(p).replace("\\", "/")


def build_qss() -> str:
    s = QSS.replace("@font", FONT).replace("@chev", _chevron())
    for k in sorted(PAL, key=len, reverse=True):
        s = s.replace("@" + k, PAL[k])
    return s


def apply(app, name: str):
    global NAME
    NAME = name if name in ("dark", "light") else "dark"
    PAL.clear()
    PAL.update(DARK if NAME == "dark" else LIGHT)
    app.setStyleSheet(build_qss())


def ping_color(ms) -> str:
    if ms is None:
        return PAL["faint"]
    return PAL["ok"] if ms < 250 else PAL["warn"] if ms < 700 else "#fb7c3c"
