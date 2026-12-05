"""SMART BOARD — Smart Interactive Whiteboard.

Run:  python main.py
"""
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ui import icons, theme                # noqa: E402
from ui.main_window import MainWindow      # noqa: E402
from ui.services import AppController      # noqa: E402


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("SMART BOARD")
    app.setStyle("Fusion")
    f = QFont()
    f.setFamilies(["Inter", "Segoe UI", "SF Pro Display", "Helvetica Neue", "Ubuntu", "Arial"])
    f.setPointSizeF(10)
    app.setFont(f)
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(QIcon(icons.logo_pixmap(64)))

    ctrl = AppController()
    win = MainWindow(ctrl)
    win.showMaximized()
    if ctrl.settings["camera"].get("autostart", True):
        ctrl.start_camera()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
