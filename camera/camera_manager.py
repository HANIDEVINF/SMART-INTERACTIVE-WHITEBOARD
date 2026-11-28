"""Real webcam through cv2.VideoCapture (OpenCV is used here only for acquisition)."""
import os
import cv2
from camera.frame_source import FrameSource


class CameraManager(FrameSource):
    name = "webcam"

    def __init__(self, cfg):
        self.cfg = cfg
        self.fps = cfg.fps
        self.cap = None

    def open(self):
        # On Windows the DirectShow backend opens faster and more reliably than the default.
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if os.name == "nt" else [cv2.CAP_ANY]
        for backend in backends:
            cap = cv2.VideoCapture(self.cfg.index, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.height)
                cap.set(cv2.CAP_PROP_FPS, self.cfg.fps)
                self.cap = cap
                self.error = ""
                return True
            cap.release()
        self.error = (f"Cannot open camera index {self.cfg.index}. Check that it is plugged in, "
                      f"not used by another program, or try another index in config.py.")
        return False

    def read(self):
        if self.cap is None:
            return False, None
        ok, frame = self.cap.read()
        if not ok or frame is None or frame.size == 0:
            return False, None
        return True, frame

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None
