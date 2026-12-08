"""Main window: the screens (main menu, whiteboard, viewer, calibration), the pointer
overlay and the remote dispatch (Next / Previous -> click at the pointer)."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (QApplication, QGraphicsOpacityEffect, QLineEdit, QAbstractSpinBox, QComboBox, QMainWindow, QStackedWidget, QVBoxLayout, QWidget)

from core.gestures import NEXT
from core.remote import RemoteAction
from . import theme
from .calibration_page import CalibrationPage
from .dashboard import DashboardPage
from .mini_camera import MiniCamera
from .overlay import HandOverlay
from .services import AppController
from .settings_dialog import SettingsDialog
from .viewer import ViewerPage
from .widgets import ConfirmDialog, Toast
from .workspace import WorkspacePage



class MainWindow(QMainWindow):
    def __init__(self, ctrl: AppController):
        super().__init__()
        self.ctrl = ctrl
        self.setWindowTitle("Smart Interactive Whiteboard")
        self.setMinimumSize(1024, 640)
        self._synth = False
        self._swallow = set()
        self._history: list[str] = []
        self.current = "home"

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QVBoxLayout(root)                 # no sidebar: the main menu is the home screen and
        h.setContentsMargins(0, 0, 0, 0)      # every screen has its own Home button
        h.setSpacing(0)
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)

        self.dashboard = DashboardPage(ctrl)
        self.workspace = WorkspacePage(ctrl)
        self.viewer = ViewerPage(ctrl)
        self.calibration = CalibrationPage(ctrl)
        self.pages = {"home": self.dashboard, "whiteboard": self.workspace,
                      "viewer": self.viewer, "presentations": self.viewer,
                      "calibration": self.calibration}
        for p in (self.dashboard, self.workspace, self.viewer, self.calibration):
            self.stack.addWidget(p)
            if hasattr(p, "toast"):
                p.toast.connect(self.toast)
            if hasattr(p, "goHome"):
                p.goHome.connect(lambda: self.navigate("home"))

        self.dashboard.startSession.connect(self.start_session)
        self.dashboard.openPage.connect(self._open_from_menu)
        self.dashboard.openSettings.connect(self.open_settings)
        self.workspace.toggleFullscreen.connect(self.toggle_fullscreen)
        self.workspace.openSettings.connect(lambda: self.open_settings(""))
        self.viewer.annotate.connect(self._annotate)
        self.viewer.presentationChanged.connect(self._on_presentation)

        # small camera window on every screen (F8), under the pointer overlay
        self.mini_cam = MiniCamera(root)
        self.mini_cam.setVisible(bool(ctrl.settings.get("mini_camera", True)))
        ctrl.frame.connect(self.mini_cam.show_frame)
        ctrl.statusChanged.connect(self._sync_mini_cam)
        ctrl.calibrationChanged.connect(self._sync_mini_cam)
        self.overlay = HandOverlay(root)
        self._toast = Toast(root)
        # hand gestures: thumb + index = zoom, 2 fingers = next, 3 fingers = previous
        self._zoom_base = self._zoom_anchor = self._zoom_target = None
        self._last_pointer_pos = None
        self._last_canvas_pos = None          # hand position on the drawing canvas (or None)
        ctrl.gesture.connect(self._on_gesture)
        ctrl.pointerChanged.connect(self._on_pointer)
        ctrl.notice.connect(lambda msg: self.toast(msg, "warning"))

        for seq, fn in (("F11", self.toggle_fullscreen), ("Esc", self._escape),
                        ("F9", self._toggle_sim), ("F8", self._toggle_mini_cam), ("Ctrl+H", lambda: self.navigate("home"))):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
        QApplication.instance().installEventFilter(self)
        self.navigate("home", record=False)

    def _open_from_menu(self, key):
        """Main-menu item. "drawing" = the whiteboard with a fresh page and the pen."""
        if key == "drawing":
            self.navigate("whiteboard")
            if not self.workspace.canvas.doc.modified:
                self.workspace.canvas.clear()
            self.workspace.select_tool("pen")
        else:
            self.navigate(key)

    def _toggle_mini_cam(self):
        on = not self.mini_cam.isVisible()
        self.ctrl.settings["mini_camera"] = on
        self.ctrl.save_settings()
        self._sync_mini_cam()
        self.toast("Camera window shown (F8 to hide)" if on else "Camera window hidden (F8 to show)", "info")

    def _sync_mini_cam(self):
        """Visible on every screen except the main menu and Calibration (they have their own camera view)."""
        show = (bool(self.ctrl.settings.get("mini_camera", True))
                and self.current not in ("calibration", "home"))      # these show the camera already
        self.mini_cam.setVisible(show)
        if not self.ctrl.camera_running:
            self.mini_cam.result = None
            self.mini_cam.clear()
        cal = self.ctrl.calibration
        self.mini_cam.corners = cal.image_corners if cal.valid else None
        self.mini_cam.place()
        self.mini_cam.raise_()
        self.overlay.raise_()

    def _toggle_sim(self):
        on = not self.ctrl.mouse_simulates_remote
        self.ctrl.set_mouse_simulation(on)
        self.toast("Mouse simulates the remote" if on else "Mouse simulation off", "info")

    # ------------------------------------------------------------- navigation
    def navigate(self, key, record=True):
        page = self.pages[key]
        # without calibration the hand works ONLY on the drawing board (whole picture = screen)
        self.ctrl.interaction.whole_picture_if_uncalibrated = key == "whiteboard"
        if record and key != self.current:
            self._history.append(self.current)
            del self._history[:-20]
        old = self.pages.get(self.current)
        if old is not page and hasattr(old, "on_hide"):
            old.on_hide()
        if self.viewer.presenting and page is not self.viewer:
            self.viewer.set_presentation(False)
        self.current = key
        if key in ("presentations", "viewer"):
            self.viewer.open_collection("lesson" if key == "presentations" else "images")
        if self.stack.currentWidget() is not page:
            self.stack.setCurrentWidget(page)
            self._fade_in(page)
        if hasattr(page, "on_show"):
            page.on_show()
        if key == "whiteboard":
            self.workspace.refresh_mode()
        self._apply_chrome()
        if hasattr(self, "mini_cam"):
            self._sync_mini_cam()

    def go_back(self):
        if self._history:
            self.navigate(self._history.pop(), record=False)
            return True
        return False

    def _fade_in(self, w):
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        a = QPropertyAnimation(eff, b"opacity", w)
        a.setDuration(220)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.finished.connect(lambda: w.setGraphicsEffect(None))
        a.start()
        self._anim = a

    def start_session(self):
        if not self.ctrl.camera_running:
            self.ctrl.start_camera()
        self.navigate("whiteboard")
        if not self.ctrl.calibration.valid:
            self.toast("Not calibrated: draw with the hand on this board; calibrate for the other screens",
                       "info")
        else:
            self.toast("Interactive session started", "success")

    def _annotate(self, path):
        self.navigate("whiteboard")
        self.workspace.annotate_image(path)
        self.toast("Slide placed on the board — draw on it", "success")

    # ------------------------------------------------------------- fullscreen
    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized() if getattr(self, "_was_max", True) else self.showNormal()
        else:
            self._was_max = self.isMaximized()
            self.showFullScreen()
        self._apply_chrome()

    def _apply_chrome(self):
        self.workspace.set_fullscreen_icon(self.isFullScreen())

    def _on_presentation(self, on):
        if on and not self.isFullScreen():
            self._was_max = self.isMaximized()
            self._pres_made_full = True
            self.showFullScreen()
        elif not on and getattr(self, "_pres_made_full", False):
            self._pres_made_full = False
            self.showMaximized() if self._was_max else self.showNormal()
        self._apply_chrome()

    def _escape(self):
        if self.viewer.presenting:
            self.viewer.set_presentation(False)
        elif self.isFullScreen():
            self.toggle_fullscreen()

    # ---------------------------------------------------------------- dialogs
    def open_settings(self, tab=""):
        SettingsDialog(self.ctrl, self, tab).exec()

    def toast(self, text, kind="info"):
        self._toast.show_message(text, kind)

    # ----------------------------------------------------- hand pointer / remote
    def _norm_to_root(self, norm) -> QPointF:
        root = self.centralWidget()
        return QPointF(norm[0] * root.width(), norm[1] * root.height())

    def _on_pointer(self, ptr):
        src = "hand" if ptr.visible else "mouse"
        if src != self.ctrl.pointer_source:
            self.ctrl.pointer_source = src
            if self.current == "whiteboard":
                self.workspace.refresh_mode()
        canvas = self.workspace.canvas
        root = self.centralWidget()
        page = self.stack.currentWidget()
        pos = self._norm_to_root(ptr.norm_xy) if ptr.visible else None
        self._last_pointer_pos = pos
        if not ptr.visible:
            self._last_canvas_pos = None
            self.overlay.set_pointer(None)
            canvas.hand_move(None)
            return
        target = self._widget_at(pos)
        hint = {"color": QColor(theme.ACCENT), "radius": 7, "active": False, "label": ""}
        if hasattr(page, "hand_hint"):
            hint = page.hand_hint(pos)
        # hand over the canvas -> live drawing / moving
        if (self.current == "whiteboard" and target is not None
                and (target is canvas or canvas.isAncestorOf(target))):
            self._last_canvas_pos = QPointF(canvas.mapFrom(root, pos.toPoint()))
            canvas.hand_move(self._last_canvas_pos)
        else:
            self._last_canvas_pos = None
            canvas.hand_off_canvas()                  # left the board: end the hand line
            canvas.hand_move(None)
            if hint and self.current == "whiteboard":
                hint = {"color": hint["color"], "radius": 7, "active": False, "label": ""}
        if self.viewer.presenting:
            self.viewer.poke_controls()
        self.overlay.set_pointer(pos, ptr.status, hint)

    # ------------------------------------------------ hand gestures (core/gestures.py)
    def _zoom_view(self):
        """The view that a zoom gesture acts on: presentation and image viewer only
        (not the drawing board, where the hand writes)."""
        if self.current in ("viewer", "presentations"):
            return self.viewer.view
        return None

    def _on_gesture(self, a):
        """index alone = write (drawing board), thumb + index = zoom (the gap between them),
        2 fingers = next, 3 fingers = previous (presentation / image viewer)."""
        view = self._zoom_view()
        if self.current == "whiteboard":
            self.workspace.canvas.finger_pen(a.draw, self._last_canvas_pos)
        if a.zoom_start and view is not None:
            self._zoom_target, self._zoom_base = view, view.zoom
            pos = self._last_pointer_pos
            self._zoom_anchor = (QPointF(view.mapFrom(self.centralWidget(), pos.toPoint()))
                                 if pos is not None else None)
        if a.zoom and self._zoom_target is view and view is not None and self._zoom_base:
            view.set_zoom(self._zoom_base * a.scale, self._zoom_anchor)
        elif not a.zoom:
            self._zoom_target = self._zoom_base = None
        if a.nav and view is not None:
            self._gesture_page(+1 if a.nav == NEXT else -1)
        self.overlay.set_gesture(a.label() if view is not None and (a.zoom or a.nav_pose) else "")

    def _gesture_page(self, d):
        """Next / previous slide or image with the fingers."""
        self.viewer.step(d)
        if self.viewer.presenting:
            self.viewer.poke_controls()
        if self._last_pointer_pos is not None:
            self.overlay.ripple(self._last_pointer_pos, "left" if d > 0 else "right")

    def _widget_at(self, root_pos: QPointF):
        # look only inside the screens: the pointer overlay, the toast and the camera window
        # float above them and must never hide the button under the hand
        pt = self.stack.mapFrom(self.centralWidget(), root_pos.toPoint())
        if not self.stack.rect().contains(pt):
            return None
        return self.stack.childAt(pt) or self.stack.currentWidget()

    def dispatch_remote(self, action: RemoteAction, source="remote"):
        """A remote button (or simulated click): click at the hand position."""
        req = self.ctrl.interaction.click_for(action, source)
        if req is None:
            why = ("calibrate the board first" if not self.ctrl.calibration.valid and self.current != "whiteboard"
                   else "hand not detected on the board")
            self.toast(f"{'Next' if action is RemoteAction.NEXT else 'Previous'} ignored — {why}", "warning")
            return
        root = self.centralWidget()
        pos = self._norm_to_root(req.norm_xy)
        self.overlay.ripple(pos, req.button)
        target = self._widget_at(pos)
        if target is None:
            return
        # widgets that understand the remote directly (canvas, image viewer)
        w = target
        while w is not None and not hasattr(w, "remote_click"):
            w = w.parentWidget()
        if w is not None:
            msg = w.remote_click(req.button, QPointF(w.mapFrom(root, pos.toPoint())))
            if msg:
                self.toast(msg, "info")
            if self.current == "whiteboard":
                self.workspace.refresh_mode()
            return
        if req.button == "left":
            self._synthesize_click(target, target.mapFrom(root, pos.toPoint()))
        else:
            # right click outside the board: navigate back (menu -> previous level)
            if not self.go_back() and self.current != "home":
                self.navigate("home")

    def _synthesize_click(self, target: QWidget, local):
        g = QPointF(target.mapToGlobal(local))
        lp = QPointF(local)
        self._synth = True
        try:
            for t in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
                ev = QMouseEvent(t, lp, g, Qt.LeftButton,
                                 Qt.LeftButton if t == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier)
                QApplication.sendEvent(target, ev)
        finally:
            self._synth = False

    def _exempt(self, w) -> bool:
        while w is not None:
            if w.property("noRemoteSim"):
                return True
            w = w.parentWidget()
        return False

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.KeyPress and isinstance(obj, QWidget) and obj.window() is self and not ev.isAutoRepeat():
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QLineEdit, QAbstractSpinBox, QComboBox)):
                name = QKeySequence(ev.key()).toString() or ev.text()
                act = self.ctrl.handle_key(ev.key(), ev.nativeScanCode(), ev.nativeVirtualKey(), name)
                if act is not None:
                    if self.ctrl.interaction.pointer.visible:
                        self.dispatch_remote(act, "remote")
                        return True
                    # no hand on the board: the key keeps its normal meaning
                    # (e.g. next slide in the viewer, next page of the lesson)
                    if self.current not in ("presentations", "viewer"):
                        why = ("calibrate the board first" if not self.ctrl.calibration.valid
                               else "hand not detected on the board")
                        self.toast(f"Remote {act.value} — {why}", "warning")
        elif (t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and not self._synth
              and isinstance(obj, QWidget) and obj.window() is self):
            # testing without a remote: mouse buttons act as the remote buttons,
            # applied at the HAND position (only while the hand is on the board)
            if (self.ctrl.mouse_simulates_remote and self.ctrl.interaction.pointer.visible
                    and ev.button() in (Qt.LeftButton, Qt.RightButton) and not self._exempt(obj)):
                if t == QEvent.MouseButtonPress:
                    self.dispatch_remote(RemoteAction.NEXT if ev.button() == Qt.LeftButton
                                         else RemoteAction.PREVIOUS, "mouse-simulation")
                self._swallow.add(ev.button())
                return True
        elif t == QEvent.MouseButtonRelease and not self._synth and ev.button() in self._swallow:
            self._swallow.discard(ev.button())
            return True
        return super().eventFilter(obj, ev)

    # ------------------------------------------------------------------ misc
    def resizeEvent(self, e):
        super().resizeEvent(e)
        root = self.centralWidget()
        self.overlay.setGeometry(root.rect())
        self.mini_cam.place()
        self.overlay.raise_()

    def showEvent(self, e):
        super().showEvent(e)
        self.overlay.setGeometry(self.centralWidget().rect())
        self._sync_mini_cam()

    def closeEvent(self, e):
        if self.workspace.canvas.doc.modified:
            if not ConfirmDialog.ask(self, "Quit Smart Interactive Whiteboard?",
                                     "The whiteboard has unsaved changes. They will be lost.",
                                     ok="Quit without saving"):
                e.ignore()
                return
        QApplication.instance().removeEventFilter(self)
        self.ctrl.stop_camera()
        self.ctrl.save_settings()
        super().closeEvent(e)
