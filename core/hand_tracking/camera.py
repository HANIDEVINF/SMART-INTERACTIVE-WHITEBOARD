"""Camera initialisation for the hand-tracking tools (OpenCV VideoCapture).

The whiteboard application keeps its own ``core/camera.py``; this small class
adds what the test tools need: backend choice on Windows, requested FPS,
actual resolution report, and a measured FPS.
"""
from __future__ import annotations

import os
import time

import cv2
import numpy as np

from .config import CameraConfig

_BACKENDS = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF, "any": cv2.CAP_ANY}


class CameraError(RuntimeError):
    pass


class VideoSource:
    def __init__(self, cfg: CameraConfig):
        self.cfg = cfg
        src = str(cfg.source).strip()
        self.is_file = not src.lstrip("-").isdigit()
        self.source = src if self.is_file else int(src)
        self.cap: cv2.VideoCapture | None = None
        self.fps_measured = 0.0
        self._t_last: float | None = None
        self.frame_index = -1

    def open(self) -> "VideoSource":
        if self.is_file:
            if not os.path.exists(self.source):
                raise CameraError(f"video file not found: {self.source}")
            self.cap = cv2.VideoCapture(self.source)
        else:
            backend = self.cfg.backend
            if backend == "auto":
                # DirectShow opens USB webcams fastest and honours resolution on Windows
                backend = "dshow" if os.name == "nt" else "any"
            self.cap = cv2.VideoCapture(self.source, _BACKENDS.get(backend, cv2.CAP_ANY))
        if not self.cap.isOpened():
            raise CameraError(f"cannot open camera/video '{self.cfg.source}'. "
                              "Check the index (0, 1, ...) and that no other app uses it.")
        if not self.is_file:
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # needed for 720p@30 on many webcams
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.height)
            self.cap.set(cv2.CAP_PROP_FPS, self.cfg.fps)
        return self

    @property
    def resolution(self) -> tuple[int, int]:
        return (int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))

    @property
    def native_fps(self) -> float:
        return float(self.cap.get(cv2.CAP_PROP_FPS) or 0.0)

    def read(self) -> np.ndarray | None:
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return None
        self.frame_index += 1
        if self.cfg.mirror and not self.is_file:
            frame = cv2.flip(frame, 1)
        now = time.perf_counter()
        if self._t_last is not None:
            inst = 1.0 / max(now - self._t_last, 1e-6)
            self.fps_measured = inst if not self.fps_measured else 0.9 * self.fps_measured + 0.1 * inst
        self._t_last = now
        return frame

    def timestamp_ms(self) -> int | None:
        """Video files: timestamp from the frame number (reproducible).
        Cameras: None (the tracker uses the clock)."""
        if not self.is_file:
            return None
        fps = self.native_fps or 30.0
        return int(round(self.frame_index * 1000.0 / fps))

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.release()
