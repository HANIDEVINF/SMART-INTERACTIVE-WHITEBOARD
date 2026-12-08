"""Settings dialog: camera, detection, remote control (key learning + log)."""
from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame,
                               QHBoxLayout, QLineEdit, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QHeaderView,
                               QScrollArea, QApplication)

from core.detection import DetectionParams
from core.remote import RemoteAction
from . import theme
from .widgets import IconBadge, button, hsep, label


def key_name(e) -> str:
    k = e.key()
    name = QKeySequence(k).toString() if k else ""
    return name or e.text() or f"0x{k:X}"


class SettingsDialog(QDialog):
    def __init__(self, ctrl, parent=None, tab=""):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setWindowTitle("Settings — Smart Interactive Whiteboard")
        self.setMinimumSize(640, 420)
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
        # each tab scrolls by itself, so the Apply / Close buttons always stay on the screen
        self.tabs.addTab(self._scroll(self._camera_tab()), "Camera")
        self.tabs.addTab(self._scroll(self._detection_tab()), "Detection")
        self.tabs.addTab(self._scroll(self._remote_tab()), "Remote control")
        lay.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        row.addStretch()
        close = button("Close", kind="ghost")
        close.clicked.connect(self.reject)
        apply = button("Apply", "check", kind="primary")
        apply.clicked.connect(self.apply)
        for b in (close, apply):                   # big enough to hit easily
            b.setMinimumSize(130, 44)
        row.addWidget(close)
        row.addWidget(apply)
        lay.addLayout(row)
        self.tabs.setCurrentIndex({"camera": 0, "detection": 1, "remote": 2}.get(tab, 0))
        self._fit_to_screen(parent)
        # the mouse wheel scrolls the page; it must never change a number or a list by accident
        # (it turned the RTSP port 554 into 550 while scrolling)
        for kind in (QSpinBox, QDoubleSpinBox, QComboBox):     # findChildren takes ONE type
            for box in self.findChildren(kind):
                box.setFocusPolicy(Qt.StrongFocus)
                box.installEventFilter(self)
        ctrl.remoteKey.connect(self._log_event)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and isinstance(obj, (QSpinBox, QDoubleSpinBox, QComboBox)):
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QScrollArea):
                area = area.parentWidget()
            if area is not None:             # scroll the page instead of changing the value
                QApplication.sendEvent(area.verticalScrollBar(), ev)
            return True
        return super().eventFilter(obj, ev)

    @staticmethod
    def _scroll(w):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(w)
        return area

    def _fit_to_screen(self, parent):
        """Never taller / wider than the screen (with Windows scaling at 125-150 % the dialog
        used to go below the taskbar and hide the Apply button)."""
        screen = (parent.screen() if parent is not None else None) or self.screen()
        avail = screen.availableGeometry()
        w = min(760, int(avail.width() * 0.9))
        h = min(680, int(avail.height() * 0.85))
        self.resize(w, h)
        self.move(avail.x() + (avail.width() - w) // 2, avail.y() + (avail.height() - h) // 2)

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
        self._cam_form = f
        cs = self.ctrl.settings["camera"]
        kind = "ip" if cs.get("type") == "ip" else "pc"
        self.cam_type = QComboBox()
        self.cam_type.addItem("PC camera (built-in / USB webcam)", "pc")
        self.cam_type.addItem("IP camera (Dahua / Alhua, RTSP)", "ip")
        self.cam_type.setCurrentIndex(max(0, self.cam_type.findData(kind)))
        f.addRow("Camera type", self.cam_type)

        # -- PC camera
        self.cam_index = QComboBox()
        self.cam_index.setEditable(True)
        self.cam_index.addItems(["0", "1", "2", "3"])
        self.cam_index.setCurrentText(str(cs.get("index", cs.get("source", "0")) if kind == "pc" else cs.get("index", "0")))
        self.cam_index.setToolTip("0 = built-in camera, 1 / 2 = USB camera")
        f.addRow("Camera number", self.cam_index)

        # -- IP camera
        self.cam_ip = QLineEdit(str(cs.get("ip", "")))
        self.cam_ip.setPlaceholderText("e.g. 192.168.1.108")
        f.addRow("Camera IP address", self.cam_ip)
        self.cam_user = QLineEdit(str(cs.get("user", "admin")))
        f.addRow("User name", self.cam_user)
        self.cam_pw = QLineEdit(self.ctrl.camera_password or str(cs.get("password", "")))
        self.cam_pw.setEchoMode(QLineEdit.Password)
        self.cam_pw.setPlaceholderText("password set when the camera was activated")
        f.addRow("Password", self.cam_pw)
        self.cam_remember = QCheckBox("Remember the password on this PC (saved in config/settings.json)")
        self.cam_remember.setChecked(bool(cs.get("password")))
        self.cam_remember.setToolTip("Off: the password is kept only until the app closes. "
                                     "Never push config/settings.json to GitHub with a password inside.")
        f.addRow("", self.cam_remember)
        self.cam_sub = QCheckBox("Use the sub-stream (recommended: much less delay)")
        self.cam_sub.setChecked(bool(cs.get("substream", True)))
        self.cam_sub.setToolTip("The main stream (2688×1520) is slow to decode and arrives seconds late. "
                                "The hand detector works at 640 px anyway.")
        f.addRow("", self.cam_sub)
        self.cam_port = self._spin(1, 65535, int(cs.get("port", 554)), "RTSP port (554 by default)")
        self.cam_channel = self._spin(1, 64, int(cs.get("channel", 1)), "Channel (1 for a single camera)")
        f.addRow("RTSP port", self.cam_port)
        f.addRow("Channel", self.cam_channel)


        # -- common
        self.cam_res = QComboBox()
        for r in ("640×480", "800×600", "1280×720"):
            self.cam_res.addItem(r)
        self.cam_res.setCurrentText(f"{cs.get('width', 640)}×{cs.get('height', 480)}")
        self.cam_res.setToolTip("PC camera only (a network camera sends its own size). "
                                "1280×720 gives a more precise fingertip.")
        f.addRow("Resolution", self.cam_res)
        self.cam_mirror = QCheckBox("Mirror the image horizontally")
        self.cam_mirror.setChecked(bool(cs.get("mirror", False)))
        f.addRow("", self.cam_mirror)
        self.cam_auto = QCheckBox("Connect the camera when the application starts")
        self.cam_auto.setChecked(bool(cs.get("autostart", True)))
        f.addRow("", self.cam_auto)

        test_row = QHBoxLayout()
        self.cam_test_btn = button("Test connection", "camera", kind="ghost", icon_color=theme.TEXT2)
        self.cam_test_btn.clicked.connect(self._test_camera)
        self.cam_test_lbl = label("", wrap=True)
        test_row.addWidget(self.cam_test_btn)
        test_row.addWidget(self.cam_test_lbl, 1)
        tw = QWidget()
        tw.setLayout(test_row)
        test_row.setContentsMargins(0, 0, 0, 0)
        f.addRow("", tw)
        self.cam_help = label("", wrap=True)
        self.cam_help.setStyleSheet(f"color:{theme.TEXT3}; font-size:12px;")
        f.addRow(self.cam_help)
        self.cam_type.currentIndexChanged.connect(self._sync_camera_rows)
        self._sync_camera_rows()
        return w

    def _sync_camera_rows(self):
        kind = self.cam_type.currentData()
        f = self._cam_form
        rows = {"pc": [self.cam_index, self.cam_res],
                "ip": [self.cam_ip, self.cam_user, self.cam_pw, self.cam_remember, self.cam_sub,
                       self.cam_port, self.cam_channel]}
        for k, widgets in rows.items():
            for wdg in widgets:
                f.setRowVisible(wdg, k == kind)
        self.cam_help.setText({
            "pc": "The laptop camera is usually 0; a USB camera is 1 or 2.",
            "ip": "Camera and PC on the same network. Test the stream in VLC first: Media > Open Network Stream, "
                  "rtsp://admin:PASSWORD@IP:554/cam/realmonitor?channel=1&subtype=1. If the camera is "
                  "plugged straight into the PC, give both a fixed IP in the same range. The stream "
                  "reconnects by itself after a drop.",
        }[kind] + "  Changing the camera means calibrating again if it moved.")

    def _camera_settings_from_form(self) -> tuple[dict, str]:
        """(camera settings, password) from the form."""
        w, h = (int(v) for v in self.cam_res.currentText().split("×"))
        kind = self.cam_type.currentData()
        new = {"type": kind, "index": self.cam_index.currentText().strip() or "0",
               "ip": self.cam_ip.text().strip().strip("\"'").strip(), "user": self.cam_user.text().strip() or "admin",
               "substream": self.cam_sub.isChecked(), "port": self.cam_port.value(),
               "channel": self.cam_channel.value(),
               "width": w, "height": h, "mirror": self.cam_mirror.isChecked(),
               "autostart": self.cam_auto.isChecked()}
        new["source"] = new["index"] if kind == "pc" else "ip"
        new["password"] = self.cam_pw.text() if (kind == "ip" and self.cam_remember.isChecked()) else ""
        return new, self.cam_pw.text()

    def _test_camera(self):
        """Open the camera from the form in a background thread and wait for a first picture."""
        import threading
        from PySide6.QtCore import QTimer
        from core.camera import Camera, describe_source, source_from_settings
        cs, pw = self._camera_settings_from_form()
        if cs["type"] == "ip" and not cs["ip"]:
            self.cam_test_lbl.setText("Enter the camera IP address first.")
            return
        state = {"done": False, "text": ""}

        def work():
            cam = Camera(source_from_settings(cs, pw), cs["width"], cs["height"], cs["mirror"])
            t0 = time.time()
            if not cam.open():
                state["text"] = "✗ " + cam.error
            else:
                frame = None
                while time.time() - t0 < 10 and frame is None:
                    ok, frame = cam.read()
                    if not ok:
                        time.sleep(0.02)
                state["text"] = (f"✓ {describe_source(cs)} works: {frame.shape[1]}×{frame.shape[0]}, "
                                 f"first picture after {time.time() - t0:.1f} s"
                                 if frame is not None else "✗ connected but no picture received")
            cam.release()
            state["done"] = True

        self.cam_test_btn.setEnabled(False)
        self.cam_test_lbl.setText("Connecting… (up to 10 s)")
        threading.Thread(target=work, daemon=True).start()
        timer = QTimer(self)

        def poll():
            if state["done"]:
                timer.stop()
                self.cam_test_btn.setEnabled(True)
                self.cam_test_lbl.setText(state["text"])
        timer.timeout.connect(poll)
        timer.start(150)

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
        self._det_form = f
        p = self.ctrl.params
        self.d_help = label("Pointer: the tip of the index finger, found by the MediaPipe hand model, "
                            "then stabilised by our tracker. Keep the whole hand visible to the camera.",
                            wrap=True)
        self.d_help.setStyleSheet(f"color:{theme.TEXT2};")
        f.addRow(self.d_help)
        self.d_roi = QCheckBox("Search only inside the calibrated board")
        self.d_roi.setChecked(p.restrict_to_board)
        f.addRow("", self.d_roi)
        f.addRow(hsep())
        reset = button("Restore defaults", "reset", kind="ghost", icon_color=theme.TEXT2)
        reset.clicked.connect(self._reset_detection)
        f.addRow("", reset)
        return w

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
        self.table.setMinimumHeight(200)          # a few rows visible; the tab scrolls for the rest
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
        self.d_roi.setChecked(p.restrict_to_board)

    def apply(self):
        c = self.ctrl
        # detection
        p = DetectionParams.from_dict(c.params.to_dict())
        p.restrict_to_board = self.d_roi.isChecked()
        c.set_detection_params(p)
        # camera
        cs = c.settings["camera"]
        new, pw = self._camera_settings_from_form()
        keys = ("type", "index", "ip", "user", "substream", "port", "channel", "width", "height", "mirror")
        cam_changed = any(cs.get(k) != new[k] for k in keys) or (new["type"] == "ip" and pw != (c.camera_password or cs.get("password", "")))
        cs.update(new)
        c.camera_password = pw if new["type"] == "ip" else None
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
