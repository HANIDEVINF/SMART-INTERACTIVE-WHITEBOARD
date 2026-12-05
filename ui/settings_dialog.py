"""Settings dialog: camera, detection, remote control (key learning + log)."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QHeaderView)

from core.detection import DetectionParams
from core.remote import RemoteAction
from . import icons, theme
from .widgets import IconBadge, button, hsep, label


def key_name(e) -> str:
    k = e.key()
    name = QKeySequence(k).toString() if k else ""
    return name or e.text() or f"0x{k:X}"


class SettingsDialog(QDialog):
    def __init__(self, ctrl, parent=None, tab=""):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setWindowTitle("Settings — SMART BOARD")
        self.setMinimumSize(720, 600)
        self._learning: RemoteAction | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(IconBadge("settings", theme.ACCENT, 38))
        head.addSpacing(6)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label("Settings", "h2"))
        col.addWidget(label("Changes are saved automatically when you press Apply.", "muted"))
        head.addLayout(col, 1)
        lay.addLayout(head)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._camera_tab(), "Camera")
        self.tabs.addTab(self._detection_tab(), "Detection")
        self.tabs.addTab(self._remote_tab(), "Remote control")
        lay.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        row.addStretch()
        close = button("Close", kind="ghost")
        close.clicked.connect(self.reject)
        apply = button("Apply", "check", kind="primary")
        apply.clicked.connect(self.apply)
        row.addWidget(close)
        row.addWidget(apply)
        lay.addLayout(row)
        self.tabs.setCurrentIndex({"camera": 0, "detection": 1, "remote": 2}.get(tab, 0))
        ctrl.remoteKey.connect(self._log_event)

    # ------------------------------------------------------------------ tabs
    def _form(self):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(20, 18, 20, 18)
        f.setHorizontalSpacing(18)
        f.setVerticalSpacing(10)
        f.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        return w, f

    def _camera_tab(self):
        w, f = self._form()
        cs = self.ctrl.settings["camera"]
        self.cam_source = QComboBox()
        self.cam_source.setEditable(True)
        self.cam_source.addItems(["0", "1", "2"])
        self.cam_source.setCurrentText(str(cs.get("source", "0")))
        self.cam_source.setToolTip("Camera index (0 = default camera) or path to a video file")
        f.addRow("Camera source", self.cam_source)
        self.cam_res = QComboBox()
        for r in ("640×480", "800×600", "1280×720"):
            self.cam_res.addItem(r)
        self.cam_res.setCurrentText(f"{cs.get('width', 640)}×{cs.get('height', 480)}")
        self.cam_res.setToolTip("Higher resolution = more precise corners but slower detection")
        f.addRow("Resolution", self.cam_res)
        self.cam_mirror = QCheckBox("Mirror the image horizontally")
        self.cam_mirror.setChecked(bool(cs.get("mirror", False)))
        f.addRow("", self.cam_mirror)
        self.cam_auto = QCheckBox("Connect the camera when the application starts")
        self.cam_auto.setChecked(bool(cs.get("autostart", True)))
        f.addRow("", self.cam_auto)
        note = label("Note: changing the camera or the resolution invalidates the calibration "
                     "if the camera moved.", wrap=True)
        note.setStyleSheet(f"color:{theme.TEXT3}; font-size:12px;")
        f.addRow(note)
        return w

    def _spin(self, lo, hi, val, tip, dbl=False, step=1.0, dec=2):
        s = QDoubleSpinBox() if dbl else QSpinBox()
        s.setRange(lo, hi)
        if dbl:
            s.setDecimals(dec)
            s.setSingleStep(step)
        s.setValue(val)
        s.setToolTip(tip)
        return s

    def _detection_tab(self):
        w, f = self._form()
        p = self.ctrl.params
        self.d_method = QComboBox()
        self.d_method.addItem("Skin colour (YCrCb)", "skin")
        self.d_method.addItem("Colour marker on the remote (HSV)", "marker")
        self.d_method.addItem("Hand landmarks (MediaPipe)", "landmarks")
        self.d_method.setToolTip("Hand landmarks: 21-point hand model (core/hand_tracking), "
                                 "never takes a face for a hand. Use pointer 'top' for the index tip.")
        self.d_method.setCurrentIndex(max(0, self.d_method.findData(p.method)))
        f.addRow("Method", self.d_method)

        def pair(a, b):
            h = QHBoxLayout()
            h.addWidget(a)
            h.addWidget(label("to", "muted"))
            h.addWidget(b)
            ww = QWidget()
            ww.setLayout(h)
            h.setContentsMargins(0, 0, 0, 0)
            return ww

        self.d_cr = (self._spin(0, 255, p.cr_min, "Cr min"), self._spin(0, 255, p.cr_max, "Cr max"))
        self.d_cb = (self._spin(0, 255, p.cb_min, "Cb min"), self._spin(0, 255, p.cb_max, "Cb max"))
        self.d_ymin = self._spin(0, 255, p.y_min, "Minimum brightness Y")
        f.addRow("Skin Cr range", pair(*self.d_cr))
        f.addRow("Skin Cb range", pair(*self.d_cb))
        f.addRow("Skin min. brightness", self.d_ymin)
        self.d_h = (self._spin(0, 180, p.h_min, "Hue min (0-180)"), self._spin(0, 180, p.h_max, "Hue max (0-180)"))
        self.d_s = self._spin(0, 255, p.s_min, "Minimum saturation")
        self.d_v = self._spin(0, 255, p.v_min, "Minimum value")
        f.addRow("Marker hue range", pair(*self.d_h))
        f.addRow("Marker min. S / V", pair(self.d_s, self.d_v))
        f.addRow(hsep())
        self.d_down = self._spin(1, 8, p.downscale, "Down-scaling factor before processing")
        self.d_morph = self._spin(0, 4, p.morph_radius, "Radius of the opening / closing")
        self.d_area = self._spin(0.01, 20.0, p.min_area_ratio * 100, "Minimum blob size (% of the image)",
                                 dbl=True, step=0.05)
        f.addRow("Down-scale factor", self.d_down)
        f.addRow("Morphology radius", self.d_morph)
        f.addRow("Min. blob size (%)", self.d_area)
        self.d_mode = QComboBox()
        self.d_mode.addItem("Centroid of the hand", "centroid")
        self.d_mode.addItem("Top-most point (fingertip / remote tip)", "top")
        self.d_mode.setCurrentIndex(0 if p.pointer_mode == "centroid" else 1)
        f.addRow("Pointer position", self.d_mode)
        self.d_roi = QCheckBox("Search only inside the calibrated board")
        self.d_roi.setChecked(p.restrict_to_board)
        f.addRow("", self.d_roi)
        self.d_cut = self._spin(0.05, 10.0, p.filter_min_cutoff, "Lower = smoother, more lag", dbl=True, step=0.1)
        self.d_beta = self._spin(0.0, 1.0, p.filter_beta, "Higher = less lag on fast moves", dbl=True,
                                 step=0.005, dec=3)
        f.addRow("Smoothing cut-off", self.d_cut)
        f.addRow("Speed coefficient", self.d_beta)
        reset = button("Restore defaults", "reset", kind="ghost", icon_color=theme.TEXT2)
        reset.clicked.connect(self._reset_detection)
        f.addRow("", reset)
        from PySide6.QtWidgets import QScrollArea
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(w)
        return sc

    def _remote_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        intro = label("A presentation remote is seen by the computer as a keyboard. Press "
                      "<b>Learn</b>, then press the matching button on the remote to record its key code. "
                      "Every key event is listed below with its codes.", wrap=True)
        intro.setTextFormat(Qt.RichText)
        intro.setStyleSheet(f"color:{theme.TEXT2};")
        lay.addWidget(intro)
        self.bind_labels = {}
        for act, title, click in ((RemoteAction.NEXT, "Next", "left click"),
                                  (RemoteAction.PREVIOUS, "Previous", "right click")):
            box = QFrame()
            box.setProperty("card", "true")
            h = QHBoxLayout(box)
            h.setContentsMargins(14, 10, 14, 10)
            h.addWidget(IconBadge("chevron-right" if act is RemoteAction.NEXT else "chevron-left",
                                  theme.SUCCESS if act is RemoteAction.NEXT else theme.WARNING, 34))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(label(f"{title} button  →  {click}", "h3"))
            lb = label("", "muted")
            col.addWidget(lb)
            self.bind_labels[act] = lb
            h.addLayout(col, 1)
            b = button("Learn", "keyboard")
            b.clicked.connect(lambda _=False, a=act, b=b: self._start_learning(a, b))
            h.addWidget(b)
            lay.addWidget(box)
        self.learn_hint = label("", wrap=True)
        self.learn_hint.setStyleSheet(f"color:{theme.ACCENT_HI}; font-weight:600;")
        lay.addWidget(self.learn_hint)
        self.sim = QCheckBox("Mouse simulates the remote while no remote is available  (F9)")
        self.sim.setToolTip("Left click = Next, right click = Previous, applied at the detected hand position")
        self.sim.setChecked(self.ctrl.mouse_simulates_remote)
        lay.addWidget(self.sim)
        lay.addWidget(label("KEY EVENT LOG", "faint"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Time", "Key", "Qt key code", "Scan code", "Virtual key", "Action"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.table, 1)
        for rec in self.ctrl.remote.log[-20:]:
            self._log_event(rec)
        self._refresh_bindings()
        return w

    # --------------------------------------------------------------- remote
    def _refresh_bindings(self):
        for act, lb in self.bind_labels.items():
            bs = self.ctrl.remote.bindings.get(act.value, [])
            lb.setText("  ·  ".join(f"{b.name or '?'} (key 0x{b.key:X}"
                                    + (f", scan {b.scan}" if b.scan else "") + ")" for b in bs) or "not set")

    def _start_learning(self, act, btn):
        self._learning = act
        self.learn_hint.setText(f"Press the {'NEXT' if act is RemoteAction.NEXT else 'PREVIOUS'} button "
                                "on the remote now…  (Esc to cancel)")
        self.setFocus()
        self.grabKeyboard()

    def keyPressEvent(self, e):
        if self.tabs.currentIndex() != 2 and self._learning is None:
            return super().keyPressEvent(e)
        if self._learning is not None:
            self.releaseKeyboard()
            if e.key() == Qt.Key_Escape:
                self.learn_hint.setText("Learning cancelled.")
            else:
                name = key_name(e)
                self.ctrl.remote.learn(self._learning, e.key(), e.nativeScanCode(), e.nativeVirtualKey(), name)
                self.ctrl.save_settings()
                self.learn_hint.setText(f"Recorded “{name}” — key 0x{e.key():X}, scan {e.nativeScanCode()}, "
                                        f"virtual key {e.nativeVirtualKey()}.")
                self._refresh_bindings()
                self.ctrl.statusChanged.emit()
            self._learning = None
            return
        if e.key() == Qt.Key_Escape:
            return super().keyPressEvent(e)
        # test mode: show which action the key triggers
        self.ctrl.handle_key(e.key(), e.nativeScanCode(), e.nativeVirtualKey(), key_name(e))

    def _log_event(self, rec):
        if not hasattr(self, "table"):
            return
        r = self.table.rowCount()
        self.table.insertRow(r)
        vals = [datetime.fromtimestamp(rec.t).strftime("%H:%M:%S"), rec.name, f"0x{rec.key:X}",
                str(rec.scan), str(rec.vk), {"next": "Next → left click", "previous": "Previous → right click"}.get(rec.action, "—")]
        for c, v in enumerate(vals):
            self.table.setItem(r, c, QTableWidgetItem(v))
        self.table.scrollToBottom()

    # --------------------------------------------------------------- apply
    def _reset_detection(self):
        p = DetectionParams()
        self.d_method.setCurrentIndex(0)
        for (a, b), lo, hi in ((self.d_cr, p.cr_min, p.cr_max), (self.d_cb, p.cb_min, p.cb_max),
                               (self.d_h, p.h_min, p.h_max)):
            a.setValue(lo)
            b.setValue(hi)
        self.d_ymin.setValue(p.y_min)
        self.d_s.setValue(p.s_min)
        self.d_v.setValue(p.v_min)
        self.d_down.setValue(p.downscale)
        self.d_morph.setValue(p.morph_radius)
        self.d_area.setValue(p.min_area_ratio * 100)
        self.d_mode.setCurrentIndex(0)
        self.d_roi.setChecked(True)
        self.d_cut.setValue(p.filter_min_cutoff)
        self.d_beta.setValue(p.filter_beta)

    def apply(self):
        c = self.ctrl
        # detection
        p = DetectionParams.from_dict(c.params.to_dict())
        p.method = self.d_method.currentData()
        p.cr_min, p.cr_max = self.d_cr[0].value(), self.d_cr[1].value()
        p.cb_min, p.cb_max = self.d_cb[0].value(), self.d_cb[1].value()
        p.y_min = self.d_ymin.value()
        p.h_min, p.h_max = self.d_h[0].value(), self.d_h[1].value()
        p.s_min, p.v_min = self.d_s.value(), self.d_v.value()
        p.downscale = self.d_down.value()
        p.morph_radius = self.d_morph.value()
        p.min_area_ratio = self.d_area.value() / 100
        p.pointer_mode = self.d_mode.currentData()
        p.restrict_to_board = self.d_roi.isChecked()
        p.filter_min_cutoff = self.d_cut.value()
        p.filter_beta = self.d_beta.value()
        c.set_detection_params(p)
        # camera
        cs = c.settings["camera"]
        w, h = (int(v) for v in self.cam_res.currentText().split("×"))
        new = {"source": self.cam_source.currentText().strip() or "0", "width": w, "height": h,
               "mirror": self.cam_mirror.isChecked(), "autostart": self.cam_auto.isChecked()}
        cam_changed = any(cs.get(k) != new[k] for k in ("source", "width", "height", "mirror"))
        cs.update(new)
        c.settings["mouse_simulates_remote"] = self.sim.isChecked()
        c.save_settings()
        if cam_changed and (c.camera_running or c.camera_state in ("connecting", "error")):
            c.restart_camera()
        c.statusChanged.emit()
        self.accept()

    def done(self, r):
        self.releaseKeyboard()
        try:
            self.ctrl.remoteKey.disconnect(self._log_event)
        except (RuntimeError, TypeError):
            pass
        super().done(r)
