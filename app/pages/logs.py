import time
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCharFormat, QColor, QTextCursor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QLineEdit, QFileDialog
from ..i18n import tr
from ..theme import PAL
from ..widgets import ibtn, page_header, Toggle, label


class LogsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.w = win
        self.lines: list[str] = []
        v = QVBoxLayout(self); v.setContentsMargins(28, 24, 28, 18); v.setSpacing(12)
        v.addWidget(page_header(tr("nav.logs")))
        row = QHBoxLayout(); row.setSpacing(8)
        self.filter = QLineEdit(); self.filter.setPlaceholderText(tr("log.filter")); self.filter.textChanged.connect(self.redraw)
        row.addWidget(self.filter, 1)
        row.addWidget(label(tr("log.autoscroll"), "muted")); self.auto = Toggle(True); row.addWidget(self.auto)
        b1 = ibtn(tr("log.clear"), "trash"); b1.clicked.connect(self.clear)
        b2 = ibtn(tr("log.save"), "save"); b2.clicked.connect(self.save)
        row.addWidget(b1); row.addWidget(b2); v.addLayout(row)
        self.view = QPlainTextEdit(); self.view.setObjectName("logview"); self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(3000); self.view.setLayoutDirection(Qt.LeftToRight); v.addWidget(self.view, 1)

    def _fmt(self, line):
        f = QTextCharFormat(); u = line.upper()
        f.setForeground(QColor(PAL["bad"] if ("ERROR" in u or "FATAL" in u) else PAL["warn"] if "WARN" in u else PAL["muted"] if "DEBUG" in u else PAL["text"]))
        return f

    def add(self, line):
        self.lines.append(line); self.lines = self.lines[-3000:]
        f = self.filter.text().lower()
        if f and f not in line.lower(): return
        c = self.view.textCursor(); c.movePosition(QTextCursor.End)
        c.insertText(line + "\n", self._fmt(line))
        if self.auto.isChecked(): self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def redraw(self):
        self.view.clear(); f = self.filter.text().lower()
        for l in self.lines:
            if not f or f in l.lower():
                c = self.view.textCursor(); c.movePosition(QTextCursor.End); c.insertText(l + "\n", self._fmt(l))

    def clear(self):
        self.lines.clear(); self.view.clear()

    def save(self):
        f, _ = QFileDialog.getSaveFileName(self, tr("log.save"), "proxyforge.log", "Log (*.log *.txt)")
        if f: open(f, "w", encoding="utf-8").write("\n".join(self.lines))
