"""Main window: sidebar navigation, screens, hand overlay, remote dispatch."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QPropertyAnimation, QSize, Qt
from PySide6.QtGui import QColor, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
                               QLabel, QLineEdit, QAbstractSpinBox, QComboBox, QMainWindow, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from core.remote import RemoteAction
from . import icons, theme
from .calibration_page import CalibrationPage
from .dashboard import DashboardPage
from .overlay import HandOverlay
from .services import AppController
from .settings_dialog import SettingsDialog
from .viewer import ViewerPage
from .widgets import ConfirmDialog, StatusPanel, Toast, label
from .workspace import WorkspacePage

NAV = [("home", "home", "Home", "Main menu"),
       ("whiteboard", "board", "Whiteboard", "Interactive whiteboard"),
       ("presentations", "presentation", "Presentations", "Lesson slides"),
       ("viewer", "images", "Image Viewer", "Your images"),
       ("calibration", "target", "Calibration", "Camera calibration")]


class MainWindow(QMainWindow):
    def __init__(self, ctrl: AppController):
        super().__init__()
        self.ctrl = ctrl
        self.setWindowTitle("SMART BOARD — Smart Interactive Whiteboard")
        self.setMinimumSize(1024, 640)
        self._synth = False
        self._swallow = set()
        self._history: list[str] = []
        self.current = "home"

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.sidebar = self._build_sidebar()
        h.addWidget(self.sidebar)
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
        self.dashboard.openPage.connect(self.navigate)
        self.dashboard.openSettings.connect(self.open_settings)
        self.workspace.toggleFullscreen.connect(self.toggle_fullscreen)
        self.workspace.openSettings.connect(lambda: self.open_settings(""))
        self.viewer.annotate.connect(self._annotate)
        self.viewer.presentationChanged.connect(self._on_presentation)

        self.overlay = HandOverlay(root)
        self._toast = Toast(root)
        ctrl.pointerChanged.connect(self._on_pointer)
        ctrl.statusChanged.connect(self._sync_sim_button)
        ctrl.notice.connect(lambda msg: self.toast(msg, "warning"))

        for seq, fn in (("F11", self.toggle_fullscreen), ("Esc", self._escape),
                        ("F9", self._toggle_sim), ("Ctrl+H", lambda: self.navigate("home"))):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
        QApplication.instance().installEventFilter(self)
        self.navigate("home", record=False)

    # ---------------------------------------------------------------- sidebar
    def _build_sidebar(self):
        f = QFrame()
        f.setObjectName("Sidebar")
        f.setFixedWidth(248)
        f.setProperty("noRemoteSim", True)
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 20, 16, 16)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(38))
        top.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        n = label("SMART BOARD")
        n.setStyleSheet("font-size:15px; font-weight:800; letter-spacing:1.6px;")
        s = label("Interactive whiteboard")
        s.setStyleSheet(f"color:{theme.TEXT3}; font-size:11px;")
        col.addWidget(n)
        col.addWidget(s)
        top.addLayout(col, 1)
        lay.addLayout(top)
        lay.addSpacing(22)
        menu_lbl = label("MENU", "faint")
        lay.addWidget(menu_lbl)
        lay.addSpacing(4)
        self.nav_group = QButtonGroup(self)
        self.nav_buttons = {}
        for key, ic, text, tip in NAV:
            b = QPushButton("   " + text)
            b.setProperty("nav", True)
            b.setCheckable(True)
            b.setIcon(icons.icon(ic, theme.TEXT2, "#FFFFFF"))
            b.setIconSize(QSize(19, 19))
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            lay.addWidget(b)
        lay.addStretch()
        self.status_panel = StatusPanel(self.ctrl)
        lay.addWidget(self.status_panel)
        self._sidebar_text = [n, s, menu_lbl, self.status_panel]
        lay.addSpacing(8)
        self.sim_btn = QPushButton()
        self.sim_btn.setProperty("nav", True)
        self.sim_btn.setCheckable(True)
        self.sim_btn.setIcon(icons.icon("mouse", theme.TEXT2, "#FFFFFF"))
        self.sim_btn.setIconSize(QSize(18, 18))
        self.sim_btn.setToolTip("Mouse simulates the remote (F9)\nLeft click = Next, right click = Previous,\n"
                                "applied at the hand position when the hand is detected")
        self.sim_btn.clicked.connect(self._toggle_sim)
        lay.addWidget(self.sim_btn)
        st = QPushButton("   Settings")
        st.setProperty("nav", True)
        st.setIcon(icons.icon("settings", theme.TEXT2))
        st.setIconSize(QSize(18, 18))
        st.setToolTip("Camera, detection and remote settings")
        st.setCursor(Qt.PointingHandCursor)
        st.clicked.connect(lambda: self.open_settings(""))
        self.settings_btn = st
        lay.addWidget(st)
        self._sync_sim_button()
        return f

    def _sync_sim_button(self):
        on = self.ctrl.mouse_simulates_remote
        self.sim_btn.setChecked(on)
        self.sim_btn.setText("" if getattr(self, "_compact", False) else "   Mouse = remote: " + ("on" if on else "off"))

    def _toggle_sim(self):
        on = not self.ctrl.mouse_simulates_remote
        self.ctrl.set_mouse_simulation(on)
        self.toast("Mouse simulates the remote" if on else "Mouse simulation off", "info")

    # ------------------------------------------------------------- navigation
    def navigate(self, key, record=True):
        page = self.pages[key]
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
        for k, b in self.nav_buttons.items():
            b.setChecked(k == key)
        if self.stack.currentWidget() is not page:
            self.stack.setCurrentWidget(page)
            self._fade_in(page)
        if hasattr(page, "on_show"):
            page.on_show()
        if key == "whiteboard":
            self.workspace.refresh_mode()
        self._apply_chrome()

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
            self.toast("Calibration required for hand tracking — the mouse works meanwhile", "warning")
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
        full = self.isFullScreen()
        # clean teaching mode: hide the sidebar on the board / viewer in fullscreen
        self.sidebar.setVisible(not (full and self.current != "home" and self.current != "calibration")
                                and not self.viewer.presenting)
        self.workspace.set_fullscreen_icon(full)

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
        if not ptr.visible:
            self.overlay.set_pointer(None)
            canvas.hand_move(None)
            return
        pos = self._norm_to_root(ptr.norm_xy)
        root = self.centralWidget()
        target = self._widget_at(pos)
        hint = {"color": QColor(theme.ACCENT), "radius": 7, "active": False, "label": ""}
        page = self.stack.currentWidget()
        if hasattr(page, "hand_hint"):
            hint = page.hand_hint(pos)
        # hand over the canvas -> live drawing / moving
        if target is not None and (target is canvas or canvas.isAncestorOf(target)):
            canvas.hand_move(QPointF(canvas.mapFrom(root, pos.toPoint())))
        else:
            canvas.hand_move(None)
            if hint and self.current == "whiteboard":
                hint = {"color": hint["color"], "radius": 7, "active": False, "label": ""}
        if self.viewer.presenting:
            self.viewer.poke_controls()
        self.overlay.set_pointer(pos, ptr.status, hint)

    def _widget_at(self, root_pos: QPointF):
        root = self.centralWidget()
        w = root.childAt(root_pos.toPoint())
        while w is not None and (w is self.overlay or w is self._toast):
            w = None
        return w

    def dispatch_remote(self, action: RemoteAction, source="remote"):
        """A remote button (or simulated click): click at the hand position."""
        req = self.ctrl.interaction.click_for(action, source)
        if req is None:
            why = "calibrate the board first" if not self.ctrl.calibration.valid else "hand not detected on the board"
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
                    # (e.g. next slide in the viewer)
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
    def _apply_compact(self):
        compact = self.width() < 1280
        if compact == getattr(self, "_compact", None):
            return
        self._compact = compact
        self.sidebar.setFixedWidth(76 if compact else 248)
        for (key, ic, text, tip), b in zip(NAV, self.nav_buttons.values()):
            b.setText("" if compact else "   " + text)
            b.setToolTip(text if compact else tip)
        for w in self._sidebar_text:
            w.setVisible(not compact)
        self.settings_btn.setText("" if compact else "   Settings")
        self._sync_sim_button()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_compact()
        root = self.centralWidget()
        self.overlay.setGeometry(root.rect())
        self.overlay.raise_()

    def showEvent(self, e):
        super().showEvent(e)
        self.overlay.setGeometry(self.centralWidget().rect())
        self.overlay.raise_()

    def closeEvent(self, e):
        if self.workspace.canvas.doc.modified:
            if not ConfirmDialog.ask(self, "Quit SMART BOARD?",
                                     "The whiteboard has unsaved changes. They will be lost.",
                                     ok="Quit without saving"):
                e.ignore()
                return
        QApplication.instance().removeEventFilter(self)
        self.ctrl.stop_camera()
        self.ctrl.save_settings()
        super().closeEvent(e)
