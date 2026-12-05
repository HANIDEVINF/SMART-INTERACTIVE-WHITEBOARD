"""Camera acquisition (OpenCV is used only to read frames from the device).

The source can be a camera index (0, 1, ...) or a path to a video file
(useful to replay a recorded lesson when no camera is available).
"""
from __future__ import annotations

import os
import time

import cv2
import numpy as np


class Camera:
    def __init__(self, source=0, width: int = 640, height: int = 480, mirror: bool = False):
        self.source = source
        self.width, self.height = width, height
        self.mirror = mirror
        self.cap: cv2.VideoCapture | None = None
        self.is_file = False
        self.fps = 0.0
        self._t_last = None
        self.error = ""

    @staticmethod
    def parse_source(src):
        """'0' -> 0 (camera index), anything else -> file path / URL."""
        if isinstance(src, int):
            return src
        s = str(src).strip()
        return int(s) if s.lstrip("-").isdigit() else s

    def open(self) -> bool:
        self.release()
        src = self.parse_source(self.source)
        self.is_file = isinstance(src, str)
        if self.is_file and not os.path.exists(src) and "://" not in src:
            self.error = f"video file not found: {src}"
            return False
        if not self.is_file and os.name == "nt":
            # DirectShow opens USB cameras much faster on Windows
            self.cap = cv2.VideoCapture(src, cv2.CAP_DSHOW)
        else:
            self.cap = cv2.VideoCapture(src)
        if not self.cap or not self.cap.isOpened():
            self.error = f"cannot open camera {src}"
            self.release()
            return False
        if not self.is_file:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.error = ""
        return True

    def read(self) -> tuple[bool, np.ndarray | None]:
        if self.cap is None:
            return False, None
        ok, frame = self.cap.read()
        if not ok and self.is_file:            # loop video files
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self.cap.read()
        if not ok or frame is None:
            self.error = "no frame received from the camera"
            return False, None
        if self.mirror:
            frame = frame[:, ::-1].copy()
        now = time.perf_counter()
        if self._t_last is not None:
            dt = now - self._t_last
            if dt > 0:
                self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt) if self.fps else 1.0 / dt
        self._t_last = now
        return True, frame

    def frame_interval(self) -> float:
        """For video files: wait to respect the native frame rate."""
        if self.is_file and self.cap is not None:
            fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
            return 1.0 / fps
        return 0.0

    @property
    def is_open(self) -> bool:
        return self.cap is not None and self.cap.isOpened()

    def release(self):
        if self.cap is not None:
            self.cap.release()
        self.cap = None
        self.fps = 0.0
        self._t_last = None
