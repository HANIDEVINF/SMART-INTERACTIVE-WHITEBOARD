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
from core.camera import Camera
from core.detection import DetectionParams, DetectionResult, HandDetector
from core.interaction import InteractionController, PointerState
from core.remote import RemoteAction, RemoteInput


def make_detector(params: DetectionParams):
    """Detector for the chosen method. "landmarks" uses the MediaPipe-based
    module core/hand_tracking (optional); if it cannot start (MediaPipe not
    installed, model missing) the skin-colour detector is used instead.
    Returns (detector, notice message or "")."""
    if params.method == "landmarks":
        try:
            from core.hand_tracking.adapter import LandmarkPointerDetector
            return LandmarkPointerDetector(params), ""
        except Exception as e:  # noqa: BLE001 - any start-up failure -> fallback
            fallback = DetectionParams.from_dict(params.to_dict())
            fallback.method = "skin"
            return HandDetector(fallback), f"Hand landmarks unavailable ({e}). Skin colour used."
    return HandDetector(params), ""


class VisionWorker(QThread):
    frameReady = Signal(object, object)       # (frame BGR ndarray, DetectionResult)
    cameraState = Signal(str, str)            # state ("connecting"|"connected"|"error"|"stopped"), message
    notice = Signal(str)                      # non-fatal message for the user (detector fallback)

    def __init__(self, cam_settings: dict, params: DetectionParams):
        super().__init__()
        self._cam_settings = dict(cam_settings)
        self._lock = threading.Lock()
        self._params = params
        self._params_dirty = True
        self._poly = None
        self._poly_dirty = True
        self._running = False
        self.keep_mask = False
        self.latest_frame: np.ndarray | None = None
        self.fps = 0.0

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
        cam = Camera(cs.get("source", 0), int(cs.get("width", 640)), int(cs.get("height", 480)),
                     bool(cs.get("mirror", False)))
        self.cameraState.emit("connecting", f"Opening camera {cs.get('source', 0)}…")
        if not cam.open():
            self.cameraState.emit("error", cam.error)
            return
        self.cameraState.emit("connected", "")
        det, det_method = None, None
        failures = 0
        while self._running:
            with self._lock:
                if self._params_dirty:
                    if det is None or self._params.method != det_method:
                        # (re)create the detector when the method changes
                        if hasattr(det, "close"):
                            det.close()
                        det, msg = make_detector(self._params)
                        det_method = self._params.method
                        if msg:
                            self.notice.emit(msg)
                    elif det.params.method == self._params.method:
                        det.set_params(self._params)
                    self._params_dirty = False
                if self._poly_dirty:
                    det.set_board_polygon(self._poly)
                    self._poly_dirty = False
            t0 = time.perf_counter()
            ok, frame = cam.read()
            if not ok:
                failures += 1
                if failures > 30:
                    self.cameraState.emit("error", cam.error or "camera disconnected")
                    break
                time.sleep(0.03)
                continue
            failures = 0
            res = det.process(frame, keep_mask=self.keep_mask)
            self.latest_frame = frame
            self.fps = cam.fps
            self.frameReady.emit(frame, res)
            wait = cam.frame_interval() - (time.perf_counter() - t0)
            if wait > 0:
                time.sleep(wait)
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
        self.remote = RemoteInput()
        self.remote.load_dict(self.settings.get("remote"))
        self.interaction = InteractionController(self.calibration)
        self.worker: VisionWorker | None = None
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
        self.worker = VisionWorker(self.settings["camera"], self.params)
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
        prev = self.last_result.status
        self.last_result = res
        ptr = self.interaction.update_pointer(res)
        self.pointerChanged.emit(ptr)
        self.frame.emit(frame, res)
        if res.status != prev:
            self.statusChanged.emit()

    def set_keep_mask(self, on: bool):
        if self.worker:
            self.worker.keep_mask = on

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
            return "ok", "Connected", f"{fps:.0f} fps"
        if s == "connecting":
            return "warn", "Connecting", ""
        if s == "error":
            return "error", "Disconnected", self.camera_message
        return "error", "Disconnected", "camera stopped"

    def status_hand(self):
        if not self.camera_running:
            return "off", "Not detected", "camera off"
        st = self.last_result.status
        if st == "tracking":
            return "ok", "Detected", f"{self.last_result.confidence * 100:.0f}% confidence"
        if st == "lost":
            return "warn", "Tracking lost", "holding last position"
        return "error", "Not detected", ""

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
