"""SMART BOARD — Smart Interactive Whiteboard.

Run:
    python main.py                               camera chosen in Settings > Camera (default: PC camera 0)
    python main.py --camera 1                    PC / USB camera number 1
    python main.py --dahua 192.168.1.108         Dahua / Alhua IP camera (asks for the password)
    python main.py --dahua 192.168.1.108 --mainstream     full resolution (more delay)
    python main.py --dahua 10.0.211.200 --direct --mirror      test WITHOUT projector: whole camera picture = screen
The camera given on the command line is saved as the new camera choice (password excepted).
"""
import argparse
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ui import icons, theme                # noqa: E402
from ui.main_window import MainWindow      # noqa: E402
from ui.services import AppController      # noqa: E402


def parse_args():
    ap = argparse.ArgumentParser(description="SMART BOARD - smart interactive whiteboard")
    ap.add_argument("--camera", metavar="N", help="PC / USB camera number (0 = built-in)")
    ap.add_argument("--dahua", metavar="IP", help="Dahua / Alhua IP camera address, e.g. 192.168.1.108")
    ap.add_argument("--cam-user", default="admin", help="IP camera user name (default admin)")
    ap.add_argument("--mainstream", action="store_true",
                    help="IP camera: full-resolution main stream (default: sub-stream, much less delay)")
    ap.add_argument("--direct", action="store_true",
                    help="test WITHOUT projector: the whole camera picture = the screen (saved as the calibration)")
    ap.add_argument("--mirror", action="store_true", help="mirror the camera picture (camera facing you)")
    args, _ = ap.parse_known_args()
    return args


def apply_camera_args(ctrl, args):
    """Command-line camera choice -> camera settings (saved, except the password)."""
    cs = ctrl.settings["camera"]
    if args.dahua:
        cs.update({"type": "ip", "ip": args.dahua, "user": args.cam_user, "substream": not args.mainstream,
                   "source": "ip"})
        if os.environ.get("CAMERA_PASSWORD"):
            ctrl.camera_password = os.environ["CAMERA_PASSWORD"]
    elif args.camera is not None:
        cs.update({"type": "pc", "index": str(args.camera), "source": str(args.camera)})
    if args.mirror:
        cs["mirror"] = True
    ctrl.save_settings()


def ask_camera_password(ctrl, parent=None) -> bool:
    """IP camera without a known password: ask for it (kept for this session only)."""
    cs = ctrl.settings["camera"]
    if cs.get("type") != "ip" or cs.get("password") or ctrl.camera_password or os.environ.get("CAMERA_PASSWORD"):
        return True
    pw, ok = QInputDialog.getText(parent, "IP camera password",
                                  f"Password of the camera {cs.get('ip', '')} (user {cs.get('user', 'admin')}):",
                                  QLineEdit.Password)
    if ok:
        ctrl.camera_password = pw
    return ok


def main():
    args = parse_args()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("SMART BOARD")
    app.setStyle("Fusion")
    f = QFont()
    f.setFamilies(["Inter", "Segoe UI", "SF Pro Display", "Helvetica Neue", "Ubuntu", "Arial"])
    f.setPointSizeF(10)
    app.setFont(f)
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(QIcon(icons.logo_pixmap(64)))

    ctrl = AppController()
    apply_camera_args(ctrl, args)
    win = MainWindow(ctrl)
    win.showMaximized()
    if args.direct:
        def on_first_frame(frame, _res):
            ctrl.frame.disconnect(on_first_frame)
            scr = win.screen().size()
            ctrl.calibrate_whole_picture(frame.shape[1], frame.shape[0], (scr.width(), scr.height()))
            win.toast("Direct test: the whole camera picture = the screen. Move your index finger.", "success")
        ctrl.frame.connect(on_first_frame)
    if ctrl.settings["camera"].get("autostart", True) or args.dahua or args.camera is not None:
        if ask_camera_password(ctrl, win):
            ctrl.start_camera()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
