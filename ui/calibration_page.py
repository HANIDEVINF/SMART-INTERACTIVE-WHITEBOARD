"""Camera calibration screen.

Uses the real calibration implementation of ``core.calibration``:
corner picking (manual or automatic detection), homography estimation (DLT),
numerical validation, visual validation (board grid re-projected into the
live image) and persistence.
"""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
                               QProgressBar, QScrollArea, QVBoxLayout, QWidget)

from core.calibration import CORNER_NAMES, Calibration, apply_homography, detect_board_corners
from . import icons, theme
from .widgets import Card, ConfirmDialog, VideoView, button, hsep, label

CORNER_COLORS = [theme.ACCENT, theme.ACCENT2, theme.SUCCESS, theme.WARNING]
SHORT = ["TL", "TR", "BR", "BL"]


class CalibrationView(VideoView):
    cornersChanged = Signal()
    checkPlaced = Signal(float, float)

    def __init__(self):
        super().__init__(radius=16, placeholder="Camera is off — press Start Calibration")
        self.setMouseTracking(True)
        self.setProperty("noRemoteSim", True)
        # corner editing uses the real mouse
        self.corners: list[list[float]] = []
        self.placing = False
        self.placing_check = False
        self.check_img = None
        self.H_inv = None
        self.board_px = (1920, 1080)
        self.show_grid = True
        self.hand = None
        self._drag = -1
        self._hover = -1

    # --- interaction -----------------------------------------------------
    def _hit(self, pos):
        for i, c in enumerate(self.corners):
            w = self.to_widget(*c)
            if (w - pos).manhattanLength() < 16:
                return i
        return -1

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self.qimage is None:
            return
        pos = e.position()
        r = self.image_rect()
        if not r.contains(pos):
            return
        x, y = self.to_image(pos)
        if self.placing_check:
            self.placing_check = False
            self.checkPlaced.emit(x, y)
            return
        i = self._hit(pos)
        if i >= 0:
            self._drag = i
            return
        if self.placing and len(self.corners) < 4:
            self.corners.append([x, y])
            if len(self.corners) == 4:
                self.placing = False
            self.cornersChanged.emit()
            self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self._drag >= 0:
            x, y = self.to_image(pos)
            w, h = self.img_size
            self.corners[self._drag] = [min(max(x, 0), w), min(max(y, 0), h)]
            self.update()
            return
        hv = self._hit(pos)
        if hv != self._hover:
            self._hover = hv
            self.update()
        self.setCursor(Qt.SizeAllCursor if hv >= 0 else
                       (Qt.CrossCursor if self.placing or self.placing_check else Qt.ArrowCursor))

    def mouseReleaseEvent(self, e):
        if self._drag >= 0:
            self._drag = -1
            self.cornersChanged.emit()

    # --- painting --------------------------------------------------------
    def paint_overlay(self, p: QPainter, r: QRectF):
        # re-projected board grid (visual validation of the homography)
        if self.H_inv is not None and self.show_grid:
            w, h = self.board_px
            p.setPen(QPen(QColor(143, 176, 154, 170), 1))          # board grid: sage
            for k in range(1, 8):
                a = apply_homography(self.H_inv, [(w * k / 8, 0), (w * k / 8, h)])
                p.drawLine(self.to_widget(*a[0]), self.to_widget(*a[1]))
            for k in range(1, 6):
                a = apply_homography(self.H_inv, [(0, h * k / 6), (w, h * k / 6)])
                p.drawLine(self.to_widget(*a[0]), self.to_widget(*a[1]))
            c = apply_homography(self.H_inv, [(w / 2, h / 2)])[0]
            cw = self.to_widget(*c)
            p.setPen(QPen(QColor("white"), 1.5))
            p.drawLine(cw + QPointF(-8, 0), cw + QPointF(8, 0))
            p.drawLine(cw + QPointF(0, -8), cw + QPointF(0, 8))
        pts = [self.to_widget(*c) for c in self.corners]
        if len(pts) >= 2:
            p.setPen(QPen(QColor(255, 255, 255, 220), 2, Qt.DashLine if len(pts) < 4 else Qt.SolidLine))
            for i in range(len(pts) - 1 + (len(pts) == 4)):
                p.drawLine(pts[i], pts[(i + 1) % len(pts)])
        f = QFont(p.font())
        f.setBold(True)
        f.setPointSizeF(8.5)
        p.setFont(f)
        for i, w in enumerate(pts):
            col = QColor(CORNER_COLORS[i])
            rad = 11 if (i == self._hover or i == self._drag) else 9
            halo = QColor(col)
            halo.setAlpha(70)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(w, rad + 7, rad + 7)
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(col)
            p.drawEllipse(w, rad, rad)
            p.setPen(QColor("white"))
            p.drawText(QRectF(w.x() - rad, w.y() - rad, 2 * rad, 2 * rad), Qt.AlignCenter, str(i + 1))
            # label
            tag = SHORT[i]
            tr = QRectF(w.x() + 14, w.y() - 26, 34, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(42, 45, 43, 210))
            p.drawRoundedRect(tr, 6, 6)
            p.setPen(col.lighter(130))
            p.drawText(tr, Qt.AlignCenter, tag)
        if self.check_img is not None:
            w = self.to_widget(*self.check_img)
            p.setPen(QPen(QColor(theme.WARNING), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(w, 8, 8)
            p.drawLine(w + QPointF(-12, 0), w + QPointF(12, 0))
            p.drawLine(w + QPointF(0, -12), w + QPointF(0, 12))
        if self.hand is not None:
            w = self.to_widget(*self.hand)
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(QColor(theme.SUCCESS))
            p.drawEllipse(w, 6, 6)
        # next-corner hint
        if self.placing and len(self.corners) < 4:
            i = len(self.corners)
            txt = f"Click corner {i + 1}: {CORNER_NAMES[i]}"
        elif self.placing_check:
            txt = "Click the physical centre of the board"
        else:
            return
        p.setFont(QFont(p.font().family(), 10, QFont.DemiBold))
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(txt) + 28
        box = QRectF(r.center().x() - tw / 2, r.top() + 14, tw, 32)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(42, 45, 43, 225))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor("white"))
        p.drawText(box, Qt.AlignCenter, txt)


class CornerChip(QFrame):
    def __init__(self, i):
        super().__init__()
        self.i = i
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)
        self.num = QLabel(str(i + 1))
        self.num.setFixedSize(22, 22)
        self.num.setAlignment(Qt.AlignCenter)
        self.text = label(CORNER_NAMES[i])
        self.text.setStyleSheet("font-size:12px; font-weight:600;")
        self.state = QLabel()
        lay.addWidget(self.num)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.state)
        self.set_done(False, False)

    def set_done(self, done, current):
        col = CORNER_COLORS[self.i]
        if done:
            self.num.setStyleSheet(f"background:{col}; color:white; border-radius:11px; font-weight:700;")
            self.state.setPixmap(icons.pixmap("check", 16, theme.SUCCESS))
        else:
            self.num.setStyleSheet(f"background:transparent; color:{theme.TEXT3}; border:1.5px solid {theme.BORDER_HI};"
                                   "border-radius:11px; font-weight:700;")
            self.state.clear()
        border = theme.ACCENT if current else theme.BORDER
        self.setStyleSheet(f"CornerChip{{background:{theme.BG0}; border:1px solid {border}; border-radius:10px;}}")


class CalibrationPage(QWidget):
    goHome = Signal()
    toast = Signal(str, str)

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        # The calibration screen is operated with the real mouse: once a
        # calibration exists the hand becomes visible, and the "mouse = remote"
        # simulation would otherwise redirect clicks on Reset / Save / corners
        # to the hand position.
        self.setProperty("noRemoteSim", True)
        self._last = 0.0
        self.pending: Calibration | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(28, 24, 24, 24)
        root.setSpacing(22)

        left = QVBoxLayout()
        left.setSpacing(14)
        head = QHBoxLayout()
        back = button("Home", "home", tip="Back to the main menu")
        back.setFocusPolicy(Qt.NoFocus)
        back.clicked.connect(self.goHome.emit)
        head.addWidget(back)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        tcol.addWidget(label("Camera Calibration", "h1"))
        tcol.addWidget(label("Map the camera image to the board using its four corners.", "muted"))
        head.addLayout(tcol, 1)
        self.cam_btn = button("Start camera", "camera", kind=None)
        self.cam_btn.clicked.connect(self._toggle_camera)
        head.addWidget(self.cam_btn, 0, Qt.AlignVCenter)
        left.addLayout(head)
        self.view = CalibrationView()
        self.view.setSizePolicy(self.view.sizePolicy().horizontalPolicy(), self.view.sizePolicy().verticalPolicy())
        left.addWidget(self.view, 1)
        opts = QHBoxLayout()
        self.cb_grid = QCheckBox("Show board grid")
        self.cb_grid.setChecked(True)
        self.cb_grid.setToolTip("Re-project the board grid into the image to check the calibration visually")
        self.cb_grid.toggled.connect(self._toggle_grid)
        opts.addWidget(self.cb_grid)
        opts.addSpacing(16)
        self.cb_mirror = QCheckBox("Mirror the camera")
        self.cb_mirror.setChecked(bool(self.ctrl.settings["camera"].get("mirror", False)))
        self.cb_mirror.setToolTip("Tick it when the camera faces you (test without projector): otherwise the "
                                  "cursor moves the opposite way to your hand. Untick it for a camera that "
                                  "films the board. Calibrate again after changing it.")
        self.cb_mirror.toggled.connect(self._toggle_mirror)
        opts.addWidget(self.cb_mirror)
        opts.addStretch()
        self.img_info = label("", "muted")
        opts.addWidget(self.img_info)
        left.addLayout(opts)
        root.addLayout(left, 1)

        # right panel
        panel = Card()
        panel.setFixedWidth(360)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)
        sc.setWidget(inner)
        pl.addWidget(sc)

        lay.addWidget(label("HOW TO CALIBRATE", "faint"))
        steps = [
            "Place the camera so the whole board is visible, then start the camera.",
            "Press <b>Start Calibration</b> and click the 4 board corners in order: "
            "top-left, top-right, bottom-right, bottom-left — or use <b>Auto-detect</b> "
            "(the screen turns white and the corners are found automatically).",
            "Drag any marker to refine it. Optionally add a <b>check point</b> at the "
            "board centre to measure the accuracy.",
            "Check that the purple grid matches the board, then <b>Save Calibration</b>.",
        ]
        for i, s in enumerate(steps):
            row = QHBoxLayout()
            n = QLabel(str(i + 1))
            n.setFixedSize(22, 22)
            n.setAlignment(Qt.AlignCenter)
            n.setStyleSheet(f"background:{theme.BG4}; border-radius:11px; font-weight:700; font-size:11px;")
            row.addWidget(n, 0, Qt.AlignTop)
            t = label(s, wrap=True)
            t.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
            t.setTextFormat(Qt.RichText)
            row.addWidget(t, 1)
            lay.addLayout(row)
        lay.addSpacing(4)
        lay.addWidget(hsep())
        lay.addSpacing(2)

        prog_head = QHBoxLayout()
        prog_head.addWidget(label("PROGRESS", "faint"))
        prog_head.addStretch()
        self.prog_text = label("0 / 4 corners", "muted")
        prog_head.addWidget(self.prog_text)
        lay.addLayout(prog_head)
        self.progress = QProgressBar()
        self.progress.setRange(0, 4)
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        lay.addWidget(self.progress)
        self.chips = [CornerChip(i) for i in range(4)]
        grid = QHBoxLayout()
        colA, colB = QVBoxLayout(), QVBoxLayout()
        for i, c in enumerate(self.chips):
            (colA if i in (0, 3) else colB).addWidget(c)
        grid.addLayout(colA)
        grid.addLayout(colB)
        lay.addLayout(grid)

        self.btn_start = button("Start Calibration", "target", kind="primary",
                                tip="Click the 4 board corners on the camera image")
        self.btn_start.clicked.connect(self.start_calibration)
        lay.addWidget(self.btn_start)
        row = QHBoxLayout()
        self.btn_auto = button("Auto-detect", "scan", tip="Project a white screen and find the board corners automatically")
        self.btn_auto.clicked.connect(self.auto_detect)
        self.btn_reset = button("Reset", "reset", kind="ghost", tip="Remove the corners and start over")
        self.btn_reset.clicked.connect(self.reset)
        row.addWidget(self.btn_auto, 1)
        row.addWidget(self.btn_reset)
        lay.addLayout(row)
        self.btn_whole = button("Whole camera picture = screen", "camera", kind="ghost",
                                tip="Test WITHOUT a projector: the full camera picture is mapped to the screen, "
                                    "so the hand is followed everywhere it is seen (like on this preview)")
        self.btn_whole.clicked.connect(self.use_whole_picture)
        lay.addWidget(self.btn_whole)
        self.btn_check = button("Add check point (centre)", "target", kind="ghost",
                                tip="Click the physical centre of the board to measure the mapping error")
        self.btn_check.clicked.connect(self.place_check)
        lay.addWidget(self.btn_check)
        self.btn_save = button("Save Calibration", "save", kind="success", icon_color=theme.SUCCESS,
                               tip="Store the calibration; it is loaded automatically next time")
        self.btn_save.clicked.connect(self.save)
        lay.addWidget(self.btn_save)

        # status box
        self.status_box = QFrame()
        sl = QHBoxLayout(self.status_box)
        sl.setContentsMargins(12, 12, 12, 12)
        sl.setSpacing(10)
        self.status_icon = QLabel()
        sl.addWidget(self.status_icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        self.status_title = label("", "h3")
        self.status_detail = label("", wrap=True)
        self.status_detail.setStyleSheet(f"color:{theme.TEXT2}; font-size:12px;")
        self.status_detail.setTextFormat(Qt.RichText)
        col.addWidget(self.status_title)
        col.addWidget(self.status_detail)
        sl.addLayout(col, 1)
        lay.addWidget(self.status_box)

        lay.addWidget(hsep())
        lay.addWidget(label("BOARD SIZE (WORLD FRAME)", "faint"))
        bs = QHBoxLayout()
        self.sp_w = QDoubleSpinBox()
        self.sp_h = QDoubleSpinBox()
        for sp, v, tip in ((self.sp_w, ctrl.calibration.board_cm[0], "Board width (cm)"),
                           (self.sp_h, ctrl.calibration.board_cm[1], "Board height (cm)")):
            sp.setRange(10, 1000)
            sp.setDecimals(1)
            sp.setSuffix(" cm")
            sp.setValue(v)
            sp.setToolTip(tip)
            sp.valueChanged.connect(self._board_size_changed)
        bs.addWidget(self.sp_w)
        bs.addWidget(label("×", "muted"))
        bs.addWidget(self.sp_h)
        lay.addLayout(bs)
        origin = label("Origin of the world frame: top-left corner of the board, x → right, y ↓ down.", wrap=True)
        origin.setStyleSheet(f"color:{theme.TEXT3}; font-size:11px;")
        lay.addWidget(origin)
        lay.addStretch()
        root.addWidget(panel)

        self.view.cornersChanged.connect(self._corners_changed)
        self.view.checkPlaced.connect(self._check_placed)
        ctrl.frame.connect(self._on_frame)
        ctrl.statusChanged.connect(self._sync_camera_button)
        self._load_existing()

    # ------------------------------------------------------------- lifecycle
    def on_show(self):
        self.ctrl.mode_text = "Calibration"
        self.ctrl.statusChanged.emit()
        self.cb_mirror.blockSignals(True)                 # may have changed in Settings > Camera
        self.cb_mirror.setChecked(bool(self.ctrl.settings["camera"].get("mirror", False)))
        self.cb_mirror.blockSignals(False)

    def on_hide(self):
        self.view.placing = self.view.placing_check = False

    def _load_existing(self):
        cal = self.ctrl.calibration
        if cal.valid:
            self.view.corners = [list(map(float, c)) for c in cal.image_corners]
            self.view.H_inv = cal.H_inv
            self.view.board_px = cal.board_px
            if cal.check_points:
                self.view.check_img = cal.check_points[0][0]
            self._show_metrics(cal, saved=self.ctrl.calibration_saved)
        else:
            self._set_status("error", "Calibration required",
                             "No calibration yet: the hand position cannot be mapped to the board.")
        self._sync_progress()
        self._sync_camera_button()

    # --------------------------------------------------------------- camera
    def _toggle_camera(self):
        if self.ctrl.camera_running:
            self.ctrl.stop_camera()
        else:
            self.ctrl.start_camera()

    def _sync_camera_button(self):
        running = self.ctrl.camera_running or self.ctrl.camera_state == "connecting"
        self.cam_btn.setText("Stop camera" if running else "Start camera")
        self.cam_btn.setIcon(icons.icon("stop" if running else "camera", theme.TEXT2))
        if not running:
            self.view.clear()
            st = self.ctrl.camera_state
            self.img_info.setText("Camera error: " + self.ctrl.camera_message if st == "error" else "")

    def _on_frame(self, frame, res):
        if not self.isVisible():
            return
        now = time.time()
        if now - self._last < 1 / 25:
            return
        self._last = now
        self.view.hand = res.point if res.detected else None
        self.view.set_frame(frame)
        self.img_info.setText(f"{frame.shape[1]}×{frame.shape[0]} px")

    # ---------------------------------------------------------- calibration
    def _board_px(self):
        scr = self.window().screen()
        s = scr.size() if scr else None
        return (s.width(), s.height()) if s else (1920, 1080)

    def start_calibration(self):
        if not self.ctrl.camera_running:
            self.ctrl.start_camera()
            self.toast.emit("Starting the camera…", "info")
        self.view.corners = []
        self.view.H_inv = None
        self.view.check_img = None
        self.view.placing = True
        self.view.update()
        self._sync_progress()
        self._set_status("warn", "Calibration in progress",
                         "Click the 4 corners of the board on the camera image, starting at the top-left.")

    def reset(self):
        had_saved = self.ctrl.has_saved_calibration()
        if self.ctrl.calibration.valid or had_saved or self.view.corners:
            if not ConfirmDialog.ask(self, "Reset calibration?",
                                     "The 4 corners and the saved calibration will be removed. "
                                     "Hand tracking needs a new calibration afterwards.", ok="Reset"):
                return
        try:
            self.ctrl.delete_saved_calibration()
        except OSError as e:
            self._set_status("error", "Reset failed", f"Could not delete the saved calibration: {e}")
            return
        self.pending = None
        self.view.corners = []
        self.view.H_inv = None
        self.view.check_img = None
        self.view.placing = False
        self.ctrl.apply_calibration(Calibration(board_cm=(self.sp_w.value(), self.sp_h.value())), saved=False)
        self.view.update()
        self._sync_progress()
        self.view.hand = None
        self._set_status("error", "Calibration required", "Corners removed. Press Start Calibration.")
        self.toast.emit("Calibration reset", "success")

    def auto_detect(self):
        if not self.ctrl.camera_running:
            self._set_status("error", "Camera not connected", "Start the camera before auto-detection.")
            return
        # show a full-screen white image on the projected display, then detect
        self._white = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self._white.setStyleSheet("background:white;")
        scr = self.window().screen()
        self._white.setGeometry(scr.geometry())
        self._white.showFullScreen()
        self._set_status("warn", "Detecting the board…", "Keep the board clear for a second.")
        QTimer.singleShot(900, self._auto_detect_grab)

    def _auto_detect_grab(self):
        frame = self.ctrl.latest_frame()
        self._white.close()
        self._white = None
        corners = detect_board_corners(frame) if frame is not None else None
        if corners is None:
            self._set_status("error", "Board not found",
                             "No bright quadrilateral was detected. Darken the room or click the corners manually.")
            return
        self.view.corners = [list(map(float, c)) for c in corners]
        self.view.placing = False
        self._corners_changed()
        self.toast.emit("Board corners detected", "success")

    def use_whole_picture(self):
        """No projector: the corners are the corners of the camera picture itself, so wherever the
        hand is seen in the camera it moves the cursor over the whole screen (also in presentations)."""
        frame = self.ctrl.latest_frame()
        if frame is None:
            self._set_status("error", "Camera not connected", "Start the camera first.")
            return
        h, w = frame.shape[:2]
        self.view.corners = [[0.0, 0.0], [float(w - 1), 0.0], [float(w - 1), float(h - 1)], [0.0, float(h - 1)]]
        self.view.check_img = None
        self.view.placing = self.view.placing_check = False
        self._corners_changed()
        self.save()
        # no projector = the camera faces you: mirror its picture so the cursor follows the hand
        # (the corners are the picture corners, so the calibration stays right)
        self.cb_mirror.setChecked(True)
        self.toast.emit("Whole camera picture = screen (test without projector). Mirror on: the cursor "
                        "follows your hand.", "success")

    def place_check(self):
        if self.pending is None and not self.ctrl.calibration.valid:
            self._set_status("error", "Corners first", "Place the 4 corners before adding a check point.")
            return
        self.view.placing_check = True
        self.view.update()

    def _check_placed(self, x, y):
        self.view.check_img = (x, y)
        self._corners_changed()

    def _corners_changed(self):
        self._sync_progress()
        if len(self.view.corners) < 4:
            return
        cal = Calibration(board_cm=(self.sp_w.value(), self.sp_h.value()),
                          image_size=self.view.img_size)
        bw, bh = self._board_px()
        checks = []
        if self.view.check_img is not None:
            checks = [(tuple(self.view.check_img), (bw / 2, bh / 2))]
        try:
            cal.compute(self.view.corners, board_px=(bw, bh), check_points=checks)
        except (ValueError, np.linalg.LinAlgError) as e:
            self.view.H_inv = None
            self.view.update()
            self._set_status("error", "Invalid corners", str(e))
            return
        self.pending = cal
        self.view.H_inv = cal.H_inv
        self.view.board_px = cal.board_px
        self.view.update()
        self.ctrl.apply_calibration(cal, saved=False)
        self._show_metrics(cal, saved=False)

    def save(self):
        cal = self.ctrl.calibration
        if not cal.valid:
            self._set_status("error", "Nothing to save", "Complete the 4 corners first.")
            return
        try:
            self.ctrl.save_calibration()
        except OSError as e:
            self._set_status("error", "Save failed", str(e))
            return
        self._show_metrics(cal, saved=True)
        self.toast.emit("Calibration saved", "success")

    def _board_size_changed(self):
        cal = self.ctrl.calibration
        cal.board_cm = (self.sp_w.value(), self.sp_h.value())
        self.ctrl.settings["board_cm"] = list(cal.board_cm)
        if cal.valid:
            self.ctrl.calibration_saved = False
            self.ctrl.statusChanged.emit()

    # --------------------------------------------------------------- display
    def _show_metrics(self, cal, saved):
        m = cal.metrics
        lines = [f"Corner reprojection error: <b>{m.get('corner_error_px', 0):.3f} px</b>",
                 f"Round-trip error: <b>{m.get('roundtrip_error_px', 0):.2e} px</b>",
                 f"Board frame: {cal.board_px[0]} × {cal.board_px[1]} px = "
                 f"{cal.board_cm[0]:.0f} × {cal.board_cm[1]:.0f} cm"]
        if "check_error_px" in m:
            lines.insert(0, f"Check-point error: <b>{m['check_error_px']:.1f} px "
                            f"({m['check_error_cm']:.1f} cm)</b>")
        if not m.get("ok", False):
            self._set_status("error", "Calibration inaccurate",
                             "<br>".join(lines) + "<br>Move the corners and try again.")
        elif saved:
            self._set_status("ok", "Calibration completed", "<br>".join(lines))
        else:
            self._set_status("warn", "Calibration computed — not saved", "<br>".join(lines))

    def _set_status(self, level, title, detail):
        col = theme.STATUS_COLORS[level]
        c = QColor(col)
        self.status_box.setStyleSheet(
            f"QFrame{{background: rgba({c.red()},{c.green()},{c.blue()},0.10);"
            f"border:1px solid rgba({c.red()},{c.green()},{c.blue()},0.40); border-radius:12px;}}"
            "QLabel{border:none; background:transparent;}")
        self.status_icon.setPixmap(icons.pixmap({"ok": "check-circle", "warn": "info", "error": "alert"}[level], 20, col))
        self.status_title.setText(title)
        self.status_detail.setText(detail)

    def _sync_progress(self):
        n = len(self.view.corners)
        self.progress.setValue(n)
        self.prog_text.setText(f"{n} / 4 corners")
        for i, chip in enumerate(self.chips):
            chip.set_done(i < n, self.view.placing and i == n)
        self.btn_save.setEnabled(n == 4)
        self.btn_check.setEnabled(n == 4)

    def _toggle_mirror(self, on):
        if bool(self.ctrl.settings["camera"].get("mirror")) == on:
            return
        self.ctrl.set_mirror(on)
        cal = self.ctrl.calibration
        if cal.valid and not cal.is_whole_picture():
            self.toast.emit("Camera mirrored: calibrate the board again (the corners moved).", "warning")

    def _toggle_grid(self, on):
        self.view.show_grid = on
        self.view.update()
