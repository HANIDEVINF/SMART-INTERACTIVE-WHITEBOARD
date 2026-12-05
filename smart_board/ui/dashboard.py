"""Home screen (main menu)."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QScrollArea,
                               QVBoxLayout, QWidget)

from . import icons, theme
from .widgets import (Card, IconBadge, IconButton, QuickCard, StatusRow, VideoView, button, hsep,
                      label)


class DashboardPage(QWidget):
    startSession = Signal()
    openPage = Signal(str)            # "whiteboard" | "presentations" | "viewer" | "calibration"
    openSettings = Signal(str)        # settings tab
    toast = Signal(str, str)

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self._last = 0.0
        self.dev = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(sc)
        inner = QWidget()
        sc.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.setSpacing(22)

        # header
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(4)
        self.greet = label("", "muted")
        col.addWidget(self.greet)
        col.addWidget(label("Welcome to SMART BOARD", "h1"))
        col.addWidget(label("Turn any whiteboard into an interactive teaching surface — "
                            "point with your hand, click with the remote.", "muted", wrap=True))
        head.addLayout(col, 1)
        set_btn = IconButton("settings", "Settings", size=42)
        set_btn.clicked.connect(lambda: self.openSettings.emit(""))
        head.addWidget(set_btn, 0, Qt.AlignTop)
        lay.addLayout(head)

        # hero
        hero = Card("hero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(32, 30, 30, 30)
        hl.setSpacing(30)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(label("READY FOR YOUR LESSON", "faint"))
        t = label("Start teaching in one click", "h1")
        t.setStyleSheet("font-size:26px;")
        left.addWidget(t)
        self.hero_sub = label("", "muted", wrap=True)
        left.addWidget(self.hero_sub)
        left.addSpacing(12)
        brow = QHBoxLayout()
        start = button("Start Interactive Session", "play", kind="hero",
                       tip="Start the camera and open the whiteboard")
        start.clicked.connect(self.startSession.emit)
        brow.addWidget(start)
        cal = button("Calibrate camera", "target", tip="Open the calibration screen")
        cal.clicked.connect(lambda: self.openPage.emit("calibration"))
        brow.addWidget(cal)
        brow.addStretch()
        left.addLayout(brow)
        left.addStretch()
        hl.addLayout(left, 3)
        right = QVBoxLayout()
        right.setSpacing(8)
        self.preview = VideoView(radius=12, placeholder="Camera preview")
        self.preview.setMinimumSize(220, 124)
        self.preview.setMaximumHeight(200)
        right.addWidget(self.preview)
        rdy = QGridLayout()
        rdy.setHorizontalSpacing(18)
        self.ready = {
            "camera": StatusRow("camera", "Camera"),
            "hand": StatusRow("hand", "Hand / pointer"),
            "calib": StatusRow("target", "Calibration"),
            "remote": StatusRow("remote", "Remote"),
        }
        for i, w in enumerate(self.ready.values()):
            rdy.addWidget(w, i // 2, i % 2)
        right.addLayout(rdy)
        hl.addLayout(right, 2)
        lay.addWidget(hero)

        # quick access
        lay.addWidget(label("QUICK ACCESS", "faint"))
        self.grid = QGridLayout()
        self.grid.setSpacing(16)
        self.cards = [
            QuickCard("pen", theme.ACCENT, "Free Drawing",
                      "Blank board with pens, colours, eraser and undo.", "Open the whiteboard"),
            QuickCard("presentation", theme.ACCENT2, "Presentations",
                      "Teach with the built-in lesson or your own slides.", "Open presentations"),
            QuickCard("images", "#22C3A6", "Image Viewer",
                      "Upload images, zoom in and out, reset the view.", "Open the image viewer"),
            QuickCard("target", theme.WARNING, "Camera Calibration",
                      "Map the camera to the board with its 4 corners.", "Open calibration"),
        ]
        for c, key in zip(self.cards, ("whiteboard", "presentations", "viewer", "calibration")):
            c.clicked.connect(lambda k=key: self.openPage.emit(k))
        self._cols = 0
        lay.addLayout(self.grid)

        # device cards
        lay.addWidget(label("DEVICES", "faint"))
        self.dev = QGridLayout()
        self.dev.setSpacing(16)
        self.dev_cards = [self._camera_card(), self._remote_card()]
        self._dev_cols = 0
        lay.addLayout(self.dev)
        lay.addStretch()
        self._relayout_cards()

        ctrl.statusChanged.connect(self.refresh)
        ctrl.frame.connect(self._on_frame)
        self.refresh()

    # -------------------------------------------------------------- devices
    def _camera_card(self):
        c = Card()
        l = QVBoxLayout(c)
        l.setContentsMargins(20, 18, 20, 18)
        l.setSpacing(10)
        h = QHBoxLayout()
        h.addWidget(IconBadge("camera", theme.ACCENT, 40))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label("Camera", "h3"))
        self.cam_detail = label("", "muted", wrap=True)
        col.addWidget(self.cam_detail)
        h.addLayout(col, 1)
        self.cam_row = StatusRow("camera", "Status")
        h.addWidget(self.cam_row)
        l.addLayout(h)
        row = QHBoxLayout()
        self.cam_btn = button("Connect", "power")
        self.cam_btn.clicked.connect(self._toggle_camera)
        cs = button("Camera settings", "settings", kind="ghost", icon_color=theme.TEXT2)
        cs.clicked.connect(lambda: self.openSettings.emit("camera"))
        row.addWidget(self.cam_btn)
        row.addWidget(cs)
        row.addStretch()
        l.addLayout(row)
        return c

    def _remote_card(self):
        c = Card()
        l = QVBoxLayout(c)
        l.setContentsMargins(20, 18, 20, 18)
        l.setSpacing(10)
        h = QHBoxLayout()
        h.addWidget(IconBadge("remote", theme.SUCCESS, 40))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label("Presentation remote", "h3"))
        self.remote_detail = label("", "muted", wrap=True)
        col.addWidget(self.remote_detail)
        h.addLayout(col, 1)
        self.remote_row = StatusRow("remote", "Status")
        h.addWidget(self.remote_row)
        l.addLayout(h)
        row = QHBoxLayout()
        self.sim_cb = QCheckBox("Mouse simulates the remote (F9)")
        self.sim_cb.setToolTip("Without a remote: left click = Next, right click = Previous,\n"
                               "applied at the HAND position when the hand is detected.")
        self.sim_cb.setChecked(self.ctrl.mouse_simulates_remote)
        self.sim_cb.toggled.connect(self.ctrl.set_mouse_simulation)
        self.sim_cb.setProperty("noRemoteSim", True)
        learn = button("Learn keys", "keyboard", kind="ghost", icon_color=theme.TEXT2,
                       tip="Record the key codes sent by your remote")
        learn.clicked.connect(lambda: self.openSettings.emit("remote"))
        row.addWidget(self.sim_cb)
        row.addStretch()
        row.addWidget(learn)
        l.addLayout(row)
        return c

    def _toggle_camera(self):
        if self.ctrl.camera_running or self.ctrl.camera_state == "connecting":
            self.ctrl.stop_camera()
            self.toast.emit("Camera stopped", "info")
        else:
            self.ctrl.start_camera()

    # --------------------------------------------------------------- refresh
    def refresh(self):
        c = self.ctrl
        h = datetime.now().hour
        part = "Good morning" if h < 12 else ("Good afternoon" if h < 18 else "Good evening")
        self.greet.setText(f"{part} · {datetime.now():%A %d %B %Y}")
        sts = {"camera": c.status_camera(), "hand": c.status_hand(),
               "calib": c.status_calibration(), "remote": c.status_remote()}
        for k, w in self.ready.items():
            w.set(*sts[k])
        self.cam_row.set(*sts["camera"])
        self.remote_row.set(*sts["remote"])
        src = c.settings["camera"].get("source", "0")
        self.cam_detail.setText(f"Source {src} · {c.settings['camera'].get('width')}×{c.settings['camera'].get('height')}"
                                + (f" · {sts['camera'][2]}" if sts["camera"][0] == "ok" else
                                   (f" · {c.camera_message}" if c.camera_state == "error" else "")))
        running = c.camera_running or c.camera_state == "connecting"
        self.cam_btn.setText("Disconnect" if running else "Connect")
        self.remote_detail.setText(f"Next: {c.remote.describe(_next())} · Previous: {c.remote.describe(_prev())}")
        self.sim_cb.blockSignals(True)
        self.sim_cb.setChecked(c.mouse_simulates_remote)
        self.sim_cb.blockSignals(False)
        missing = [n for k, n in (("camera", "connect the camera"), ("calib", "calibrate the board"))
                   if sts[k][0] != "ok"]
        if missing:
            self.hero_sub.setText("Before you start: " + " and ".join(missing) + ". "
                                  "You can still draw with the mouse in the meantime.")
        else:
            self.hero_sub.setText("Camera connected and board calibrated. Point at the board and "
                                  "use the remote (or the mouse) to interact.")
        if not c.camera_running:
            self.preview.clear()

    def _on_frame(self, frame, res):
        if not self.isVisible():
            return
        now = time.time()
        if now - self._last > 1 / 15:
            self._last = now
            self.preview.set_frame(frame)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout_cards()

    def _relayout_cards(self):
        dcols = 2 if self.width() > 1150 or self.width() == 0 else 1
        if self.dev is not None and dcols != self._dev_cols:
            self._dev_cols = dcols
            for c in self.dev_cards:
                self.dev.removeWidget(c)
            for i, c in enumerate(self.dev_cards):
                self.dev.addWidget(c, i // dcols, i % dcols)
        cols = 4 if self.width() > 1100 or self.width() == 0 else 2
        if cols == self._cols:
            return
        self._cols = cols
        for c in self.cards:
            self.grid.removeWidget(c)
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, i // cols, i % cols)

    def on_show(self):
        self.ctrl.mode_text = "Main menu"
        self.ctrl.statusChanged.emit()


def _next():
    from core.remote import RemoteAction
    return RemoteAction.NEXT


def _prev():
    from core.remote import RemoteAction
    return RemoteAction.PREVIOUS
