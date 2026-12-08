"""Main menu (home screen) with one level of submenu, in the "paper notebook" style.

Main menu                         Submenu "Settings / Calibration"
  Start Whiteboard                  Calibrate the board (4 corners)
  Open Presentation                 Camera
  Drawing Board                     Pointer detection (hand)
  Image Viewer                      Remote buttons (key codes)
  Settings / Calibration  ->        Back to main menu
  [Camera card: live picture]       [Camera card: live picture]

Every item is a large index card, so it can be selected with the pointer and the
remote (Next = left click).
The camera card shows what the camera films, with the calibrated board outline and
the detected pointer, plus the pointer and remote status.
"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QPushButton, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import icons, theme
from .widgets import StatusDot, button, label
from .workspace import TrackingPreview

MAIN_ITEMS = [  # key, icon, title, description, edge colour (None = navy filled card)
    ("start", "play", "Start Whiteboard", "Connect the camera and begin", None),
    ("presentations", "presentation", "Open Presentation", "Lesson slides, Previous / Next", theme.TEAL),
    ("drawing", "pen", "Drawing Board", "Pens, eraser, undo and redo", theme.OCHRE),
    ("viewer", "images", "Image Viewer", "Load an image, zoom, reset", theme.PLUM),
    ("submenu", "settings", "Settings / Calibration", "Camera, pointer, remote", theme.SLATE),
]
SUB_ITEMS = [
    ("calibration", "target", "Calibrate the board", "Click the 4 corners in the camera picture", None),
    ("set:camera", "camera", "Camera", "PC camera or IP camera", theme.TEAL),
    ("set:detection", "hand", "Pointer detection", "Index fingertip, board area", theme.OCHRE),
    ("set:remote", "remote", "Remote buttons", "Learn the key codes of Next and Previous", theme.PLUM),
    ("back", "arrow-left", "Back to main menu", "", theme.SLATE),
]


def menu_card(icon_name, title, desc, edge) -> QPushButton:
    """Index card: coloured top edge (or navy filled for the main action), icon, serif title
    and a short description. The labels are transparent to the mouse, so the pointer (and
    the remote click) always hits the button itself."""
    filled = edge is None
    b = QPushButton()
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)          # remote keys must not press the focused card
    # The global style gives every button a small min-height and Qt buttons do not grow
    # vertically by default: the card sets its own height and expands to fill its grid row.
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    if filled:
        b.setStyleSheet(f"QPushButton {{ min-height: 150px; background: {theme.ACCENT}; border: 1px solid {theme.ACCENT}; "
                        f"border-bottom: 3px solid #0F1729; border-radius: 0; }}"
                        f"QPushButton:hover {{ background: {theme.ACCENT_HI}; }}")
    else:
        b.setStyleSheet(f"QPushButton {{ min-height: 150px; background: {theme.BG1}; border: 1px solid {theme.BORDER}; "
                        f"border-top: 6px solid {edge}; border-radius: 0; }}"
                        f"QPushButton:hover {{ background: {theme.BG3}; border-color: {theme.ACCENT2}; "
                        f"border-top: 6px solid {edge}; }}")
    fg, fg2, ic_col = ("#FFFFFF", "#C9D2E3", "#FFFFFF") if filled else (theme.TEXT, theme.TEXT2, edge)
    col = QVBoxLayout(b)
    col.setContentsMargins(24, 20, 24, 20)
    col.setSpacing(6)
    ic = label("")
    ic.setPixmap(icons.pixmap(icon_name, 40, ic_col))
    col.addWidget(ic)
    col.addStretch()
    t = label(title)
    t.setWordWrap(True)
    t.setStyleSheet(f"color:{fg}; font-family:{theme.SERIF_FAMILY}; font-size:26px; font-weight:700;")
    col.addWidget(t)
    parts = [ic, t]
    if desc:
        d = label(desc)
        d.setWordWrap(True)
        d.setStyleSheet(f"color:{fg2}; font-size:16px;")
        col.addWidget(d)
        parts.append(d)
    for w in parts:
        w.setAttribute(Qt.WA_TransparentForMouseEvents)
    return b


class CameraCard(QFrame):
    """Small window with what the camera films (board outline + detected pointer)."""

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.setStyleSheet(f"CameraCard {{ background: {theme.BG1}; border: 1px solid {theme.BORDER}; "
                           f"border-top: 6px solid {theme.ACCENT}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        t = label("Camera")
        t.setStyleSheet(f"font-family:{theme.SERIF_FAMILY}; font-size:20px; font-weight:700;")
        head.addWidget(t)
        head.addStretch()
        self.dot = StatusDot(9)
        self.state = label("")
        self.state.setStyleSheet("font-weight:600;")
        head.addWidget(self.dot)
        head.addWidget(self.state)
        self.connect_btn = button("Connect", "camera")
        self.connect_btn.setFocusPolicy(Qt.NoFocus)
        self.connect_btn.clicked.connect(self._toggle)
        head.addWidget(self.connect_btn)
        lay.addLayout(head)
        self.view = TrackingPreview()
        self.view.setMinimumHeight(110)
        self.view.setMaximumHeight(16777215)          # TrackingPreview is fixed-height elsewhere
        self.view.radius = 0
        lay.addWidget(self.view, 1)
        self.info = label("")
        self.info.setStyleSheet(f"color:{theme.TEXT2}; font-size:14px;")
        lay.addWidget(self.info)

    def _toggle(self):
        if self.ctrl.camera_running or self.ctrl.camera_state == "connecting":
            self.ctrl.stop_camera()
        else:
            self.ctrl.start_camera()

    def refresh(self):
        c = self.ctrl
        level, text, _ = c.status_camera()
        self.dot.set_level(level)
        self.state.setText("Live" if c.camera_running else text)
        running = c.camera_running or c.camera_state == "connecting"
        self.connect_btn.setText("Stop" if running else "Connect")
        self.info.setText(f"Pointer: {c.status_hand()[1]}   ·   Remote: {c.status_remote()[1]}")
        if not running:
            self.view.clear()
        cal = c.calibration
        self.view.corners = cal.image_corners if cal.valid else None

    def show_frame(self, frame, res):
        self.view.result = res
        self.view.set_frame(frame)


class DashboardPage(QWidget):
    startSession = Signal()
    openPage = Signal(str)            # "presentations" | "viewer" | "calibration" | "drawing"
    openSettings = Signal(str)        # settings tab: "camera" | "detection" | "remote"
    toast = Signal(str, str)

    MARGIN_X = 112                    # the notebook's vertical margin line

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self._last_frame = 0.0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.MARGIN_X + 38, 36, 64, 24)
        outer.setSpacing(20)

        title = label("Smart Interactive Whiteboard")
        title.setStyleSheet(f"font-family:{theme.SERIF_FAMILY}; font-size:44px; font-weight:700;")
        outer.addWidget(title)
        sub = label("Point at the board with your index finger. Next = left click, "
                    "Previous = right click.", wrap=True)
        sub.setStyleSheet(f"color:{theme.TEXT2}; font-size:19px;")
        outer.addWidget(sub)

        # main menu and submenu share the same place; each has its own camera card
        self.cameras = [CameraCard(ctrl), CameraCard(ctrl)]
        self.menus = QStackedWidget()
        self.main_menu = self._grid(MAIN_ITEMS, self.cameras[0])
        self.sub_menu = self._grid(SUB_ITEMS, self.cameras[1])
        self.menus.addWidget(self.main_menu)
        self.menus.addWidget(self.sub_menu)
        outer.addWidget(self.menus, 1)

        foot = QHBoxLayout()
        self.where = label("")
        self.where.setStyleSheet(f"color:{theme.TEXT3}; font-size:14px;")
        foot.addWidget(self.where)
        foot.addStretch()
        self.sim_cb = QCheckBox("Mouse acts as the remote (F9)")
        self.sim_cb.setToolTip("Without a remote: left click = Next, right click = Previous,\n"
                               "applied at the pointer position when a pointer is detected")
        self.sim_cb.toggled.connect(self.ctrl.set_mouse_simulation)
        foot.addWidget(self.sim_cb)
        outer.addLayout(foot)

        ctrl.statusChanged.connect(self.refresh)
        ctrl.frame.connect(self._on_frame)
        ctrl.calibrationChanged.connect(self.refresh)
        self.refresh()

    def _grid(self, items, camera_card):
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(22)
        for k, (key, ic, title, desc, edge) in enumerate(items):
            b = menu_card(ic, title, desc, edge)
            b.clicked.connect(lambda _=False, key=key: self._select(key))
            g.addWidget(b, k // 3, k % 3)
        g.addWidget(camera_card, 1, 2)
        for c in range(3):
            g.setColumnStretch(c, 1)
        for r in range(2):
            g.setRowStretch(r, 1)
        return w

    def _select(self, key):
        """A menu item was chosen (mouse or remote at the pointer)."""
        if key == "start":
            self.startSession.emit()
        elif key == "submenu":
            self.menus.setCurrentWidget(self.sub_menu)
            self.where.setText("Main menu  ›  Settings / Calibration")
        elif key == "back":
            self.menus.setCurrentWidget(self.main_menu)
            self.where.setText("Main menu")
        elif key.startswith("set:"):
            self.openSettings.emit(key[4:])
        else:
            self.openPage.emit(key)

    def _on_frame(self, frame, res):
        """Live picture in the camera card, about 12 images per second (saves CPU)."""
        now = time.monotonic()
        if not self.isVisible() or now - self._last_frame < 0.08:
            return
        self._last_frame = now
        card = self.cameras[1] if self.menus.currentWidget() is self.sub_menu else self.cameras[0]
        card.show_frame(frame, res)

    def refresh(self):
        for card in self.cameras:
            card.refresh()
        self.sim_cb.blockSignals(True)
        self.sim_cb.setChecked(self.ctrl.mouse_simulates_remote)
        self.sim_cb.blockSignals(False)

    def paintEvent(self, e):
        """Ruled notebook paper: horizontal lines every 40 px and a vertical margin line."""
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG0))
        p.setPen(QPen(QColor(theme.RULE), 1))
        for y in range(39, self.height(), 40):
            p.drawLine(0, y, self.width(), y)
        p.setPen(QPen(QColor(theme.ACCENT2), 2))
        p.drawLine(self.MARGIN_X, 0, self.MARGIN_X, self.height())
        p.end()

    def on_show(self):
        self.menus.setCurrentWidget(self.main_menu)
        self.where.setText("Main menu")
        self.ctrl.mode_text = "Main menu"
        self.ctrl.statusChanged.emit()

