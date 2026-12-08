"""Bridge between the vision core and the Qt interface.

* ``VisionWorker`` runs camera acquisition + detection in a background thread
  so the interface never freezes.
* ``AppController`` owns the shared state (settings, calibration, remote,
  interaction) and exposes the REAL system status to every screen through Qt
  signals. Status indicators are computed from this state, never hard-coded.
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, QThread, QTimer, Signal

from core import settings as cfg
from core.calibration import Calibration
from core.camera import Camera, describe_source, source_from_settings
from core.detection import DetectionParams, DetectionResult, PointerDetector
from core.gestures import HandActions
from core.interaction import InteractionController
from core.remote import RemoteAction, RemoteInput


class VisionWorker(QThread):
    frameReady = Signal(object, object)       # (frame BGR ndarray, DetectionResult)
    cameraState = Signal(str, str)            # state ("connecting"|"connected"|"error"|"stopped"), message
    notice = Signal(str)                      # non-fatal message for the user (detector fallback)

    NETWORK_GIVE_UP_S = 60.0                  # network camera: error after this long without any picture
    LOCAL_GIVE_UP_S = 5.0                     # PC camera: error after this long without any picture

    def __init__(self, cam_settings: dict, params: DetectionParams, password: str | None = None):
        super().__init__()
        self._cam_settings = dict(cam_settings)
        self._password = password
        self._lock = threading.Lock()
        self._params = params
        self._params_dirty = True
        self._poly = None
        self._poly_dirty = True
        self._running = False
        self.latest_frame: np.ndarray | None = None
        self.fps = 0.0
        # the interface has not shown the last picture yet: the next ones are not sent
        # (otherwise Qt queues them and the cursor / video fall seconds behind)
        self.gui_busy = False

    # thread-safe setters (called from the GUI thread)
    def set_params(self, params: DetectionParams):
        with self._lock:
            self._params, self._params_dirty = params, True

    def set_board_polygon(self, poly):
        with self._lock:
            self._poly, self._poly_dirty = poly, True

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        self._running = True
        cs = self._cam_settings
        source = source_from_settings(cs, self._password)
        cam = Camera(source, int(cs.get("width", 640)), int(cs.get("height", 480)),
                     bool(cs.get("mirror", False)))
        self.cameraState.emit("connecting", f"Opening {describe_source(cs)}…")
        if not cam.open():
            self.cameraState.emit("error", cam.error)
            return
        self.cameraState.emit("connected", "")
        det = None
        actions = HandActions()               # zoom / next / previous from the fingers (core/gestures.py)
        pending_nav, pending_zoom_start = None, False   # kept until a picture reaches the interface
        waiting = False                       # network camera: picture lost, reconnecting
        while self._running:
            with self._lock:
                if self._params_dirty:
                    if det is None:
                        det = PointerDetector(self._params)
                        if det.note:
                            self.notice.emit(det.note)
                    else:
                        det.set_params(self._params)
                    self._params_dirty = False
                if self._poly_dirty:
                    det.set_board_polygon(self._poly)
                    self._poly_dirty = False
            ok, frame = cam.read()
            if not ok:
                # no NEW frame yet (normal between two frames) or the camera stopped
                # sending; a network stream is reopened by the camera thread
                lost = cam.seconds_without_frame()
                if cam.is_network and lost > 2.0 and not waiting:
                    waiting = True
                    self.cameraState.emit("connecting", "Camera signal lost - reconnecting…")
                if lost > (self.NETWORK_GIVE_UP_S if cam.is_network else self.LOCAL_GIVE_UP_S):
                    self.cameraState.emit("error", cam.error or "camera disconnected")
                    break
                time.sleep(0.004)
                continue
            if waiting:
                waiting = False
                self.cameraState.emit("connected", "")
            res = det.process(frame)
            hand = res.landmarks if res.status == "tracking" else None
            res.gesture = actions.update(hand, time.monotonic())
            pending_nav = res.gesture.nav or pending_nav
            pending_zoom_start = pending_zoom_start or res.gesture.zoom_start
            if det.note != getattr(self, "_last_note", ""):       # tell the user once per message
                self._last_note = det.note
                if det.note:
                    self.notice.emit(det.note)
            if det.failed and not getattr(self, "_fail_told", False):   # the hand model keeps crashing
                self._fail_told = True
                self.notice.emit("Hand detection stopped working - restart the camera.")
            self.latest_frame = frame
            self.fps = cam.fps
            if not self.gui_busy:              # never queue pictures faster than the interface shows them
                self.gui_busy = True
                # a page change / zoom start seen on a picture that was skipped is not lost
                res.gesture.nav, res.gesture.zoom_start = pending_nav, pending_zoom_start
                pending_nav, pending_zoom_start = None, False
                self.frameReady.emit(frame, res)
        cam.release()
        if hasattr(det, "close"):
            det.close()
        if not self._running:
            self.cameraState.emit("stopped", "")


class AppController(QObject):
    frame = Signal(object, object)           # frame, DetectionResult
    pointerChanged = Signal(object)          # PointerState
    statusChanged = Signal()
    calibrationChanged = Signal()
    remoteKey = Signal(object)               # KeyEventRecord (for the learn dialog / log)
    notice = Signal(str)                     # non-fatal message (e.g. detector fallback)
    gesture = Signal(object)                 # core.gestures.Actions (zoom, next / previous)

    def __init__(self):
        super().__init__()
        self.settings = cfg.load()
        self.params = DetectionParams.from_dict(self.settings.get("detection"))
        self.calibration = Calibration(board_cm=tuple(self.settings.get("board_cm", (200, 120))))
        self.calibration_saved = False
        if os.path.exists(cfg.CALIBRATION_PATH):
            try:
                self.calibration = Calibration.load(cfg.CALIBRATION_PATH)
                self.calibration_saved = self.calibration.valid
            except Exception as e:  # corrupted file -> calibration required
                print("calibration load failed:", e)
        # No calibration or "whole camera picture = screen": the camera faces the presenter, so
        # its picture must be mirrored (as in the friend's version), otherwise the cursor moves
        # the opposite way to the hand. Older versions left the mirror off: switched on once here
        # (afterwards the user's choice in Calibration / Settings is kept).
        cs = self.settings["camera"]
        if not self.settings.get("mirror_checked"):
            if (not self.calibration.valid or self.calibration.is_whole_picture()) and not cs.get("mirror"):
                cs["mirror"] = True
            self.settings["mirror_checked"] = True
            cfg.save(self.settings)
        self.remote = RemoteInput()
        self.remote.load_dict(self.settings.get("remote"))
        self.interaction = InteractionController(self.calibration)
        self.worker: VisionWorker | None = None
        # IP camera password for this session when "remember" is off (never written to disk);
        # also CAMERA_PASSWORD in the environment
        self.camera_password: str | None = None
        self.camera_state, self.camera_message = "stopped", ""
        self.last_result = DetectionResult()
        self.mode_text = "Dashboard"
        self.pointer_source = "mouse"            # "hand" when the camera pointer is active
        # re-evaluate time-based statuses (hand lost, remote idle)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self.statusChanged.emit)
        self._tick.start(1000)

    # -- camera ---------------------------------------------------------------
    @property
    def camera_running(self) -> bool:
        return self.worker is not None and self.worker.isRunning() and self.camera_state == "connected"

    def start_camera(self):
        if self.worker and self.worker.isRunning():
            return
        self.worker = VisionWorker(self.settings["camera"], self.params, self.camera_password)
        self.worker.frameReady.connect(self._on_frame)
        self.worker.cameraState.connect(self._on_camera_state)
        self.worker.notice.connect(self.notice.emit)
        self.worker.set_board_polygon(self.calibration.image_corners if self.calibration.valid else None)
        self.worker.start()

    def stop_camera(self):
        if self.worker:
            self.worker.stop()
            self.worker = None
        self._on_camera_state("stopped", "")

    def set_mirror(self, on: bool):
        """Mirror the camera picture (camera facing the presenter). Restarts the camera."""
        cs = self.settings["camera"]
        if bool(cs.get("mirror")) == bool(on):
            return
        cs["mirror"] = bool(on)
        self.save_settings()
        if self.worker is not None:
            self.restart_camera()

    def restart_camera(self):
        self.stop_camera()
        self.start_camera()

    def _on_camera_state(self, state, msg):
        self.camera_state, self.camera_message = state, msg
        if state != "connected":
            self.last_result = DetectionResult()
            self.pointerChanged.emit(self.interaction.update_pointer(self.last_result))
        self.statusChanged.emit()

    def _on_frame(self, frame, res: DetectionResult):
        try:
            size = (frame.shape[1], frame.shape[0])
            cal = self.calibration
            if cal.valid and tuple(cal.image_size) != size:
                # camera picture size changed (e.g. IP camera switched to the sub-stream):
                # same view, so the calibrated corners are scaled instead of calibrating again
                self.apply_calibration(cal.rescaled(size), saved=self.calibration_saved)
                if self.calibration_saved:
                    self.calibration.save(cfg.CALIBRATION_PATH)
                self.notice.emit(f"Camera picture is now {size[0]}×{size[1]}: calibration adapted. "
                                 "Check the grid in Calibration.")
                return                         # this result used the old board corners
            prev = self.last_result.status
            self.last_result = res
            ptr = self.interaction.update_pointer(res)
            self.pointerChanged.emit(ptr)
            if res.gesture is not None:
                self.gesture.emit(res.gesture)
            self.frame.emit(frame, res)
            if res.status != prev:
                self.statusChanged.emit()
        finally:
            if self.worker is not None:
                self.worker.gui_busy = False   # ready for the next picture

    def latest_frame(self):
        return self.worker.latest_frame if self.worker else None

    # -- detection parameters ---------------------------------------------------
    def set_detection_params(self, params: DetectionParams):
        self.params = params
        self.settings["detection"] = params.to_dict()
        if self.worker:
            self.worker.set_params(params)

    # -- calibration -------------------------------------------------------------
    def apply_calibration(self, cal: Calibration, saved: bool):
        self.calibration = cal
        self.interaction.calibration = cal
        self.calibration_saved = saved and cal.valid
        if self.worker:
            self.worker.set_board_polygon(cal.image_corners if cal.valid else None)
        self.calibrationChanged.emit()
        self.statusChanged.emit()

    def calibrate_whole_picture(self, img_w: int, img_h: int, board_px):
        """Test without a projector: the whole camera picture = the screen (saved like a calibration)."""
        cal = Calibration(board_cm=tuple(self.settings.get("board_cm", (200, 120))), image_size=(img_w, img_h))
        cal.compute([(0, 0), (img_w - 1, 0), (img_w - 1, img_h - 1), (0, img_h - 1)], board_px=board_px)
        self.apply_calibration(cal, saved=False)
        self.save_calibration()

    def has_saved_calibration(self) -> bool:
        return os.path.exists(cfg.CALIBRATION_PATH)

    def delete_saved_calibration(self):
        """Remove the calibration file so it is not reloaded at the next start."""
        if os.path.exists(cfg.CALIBRATION_PATH):
            os.remove(cfg.CALIBRATION_PATH)
        self.calibration_saved = False

    def save_calibration(self):
        self.calibration.save(cfg.CALIBRATION_PATH)
        self.calibration_saved = True
        self.calibrationChanged.emit()
        self.statusChanged.emit()

    # -- remote -------------------------------------------------------------------
    def handle_key(self, key, scan, vk, name) -> RemoteAction | None:
        act = self.remote.handle_key(key, scan, vk, name)
        self.remoteKey.emit(self.remote.log[-1])
        if act:
            self.statusChanged.emit()
        return act

    @property
    def mouse_simulates_remote(self) -> bool:
        return bool(self.settings.get("mouse_simulates_remote", True))

    def set_mouse_simulation(self, on: bool):
        self.settings["mouse_simulates_remote"] = bool(on)
        self.save_settings()
        self.statusChanged.emit()

    def save_settings(self):
        self.settings["remote"] = self.remote.to_dict()
        self.settings["detection"] = self.params.to_dict()
        cfg.save(self.settings)

    # -- status (green / yellow / red), computed from real state ------------------
    def status_camera(self):
        s = self.camera_state
        if s == "connected":
            fps = self.worker.fps if self.worker else 0
            return "ok", "Connected", f"{describe_source(self.settings['camera'])} · {fps:.0f} fps"
        if s == "connecting":
            return "warn", "Connecting", self.camera_message or describe_source(self.settings["camera"])
        if s == "error":
            return "error", "Disconnected", self.camera_message
        return "error", "Disconnected", "camera stopped"

    def status_hand(self):
        if not self.camera_running:
            return "off", "Not detected", "camera off"
        st = self.last_result.status
        if st == "tracking":
            return "ok", "Hand detected", f"{self.last_result.confidence * 100:.0f}% confidence"
        if st == "lost":
            return "warn", "Tracking lost", "holding last position"
        return "error", "Hand: not seen", ""

    def status_calibration(self):
        c = self.calibration
        if c.valid and self.calibration_saved:
            return "ok", "Completed", "saved"
        if c.valid:
            return "warn", "Not saved", "save it to keep it"
        return "error", "Required", ""

    def status_remote(self):
        t = self.remote.last_event_time
        if t is not None and time.time() - t < 600:
            return "ok", "Connected", f"last press {int(time.time() - t)} s ago"
        if self.mouse_simulates_remote:
            return "warn", "Mouse simulation", "L-click = Next · R-click = Previous"
        return "error", "Not detected", "press a remote button"
