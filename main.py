import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PySide6.QtWidgets import QApplication
from app.ui import MainWindow, load_fonts


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("ProxyForge")
    load_fonts()
    w = MainWindow(start_minimized="--minimized" in sys.argv)
    if not (w.start_minimized and w.store.settings.start_minimized):
        w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
