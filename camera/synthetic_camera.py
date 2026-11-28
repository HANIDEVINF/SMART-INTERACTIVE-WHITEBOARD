"""Artificial camera: generates frames with NumPy and a red laser dot moving on a known path.

Because the true position is known, we can measure the detector's error without any hardware.
"""
import math
import time
import numpy as np
from camera.frame_source import FrameSource
from utils.drawing_utils import draw_disc

PATTERNS = ("circle", "lissajous", "sweep", "static", "blink")


class SyntheticCamera(FrameSource):
    name = "synthetic"

    def __init__(self, width=640, height=480, fps=30, pattern="circle", seed=0,
                 noise=6, realtime=True, with_distractors=True):
        if pattern not in PATTERNS:
            raise ValueError(f"pattern must be one of {PATTERNS}")
        self.w, self.h, self.fps = width, height, fps
        self.pattern, self.seed, self.noise = pattern, seed, noise
        self.realtime = realtime
        self.with_distractors = with_distractors
        self.truth = None          # ground-truth dot position of the LAST frame (or None if hidden)
        self.restart()

    # ---- FrameSource API
    def restart(self):
        self._i = 0
        self._rng = np.random.default_rng(self.seed)
        self._t_next = time.monotonic()
        self._background = self._make_background()

    def read(self):
        if self.realtime:                       # behave like a real camera: one frame every 1/fps s
            delay = self._t_next - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._t_next = max(self._t_next, time.monotonic() - 1.0 / self.fps) + 1.0 / self.fps
        t = self._i / self.fps
        self._i += 1
        frame = self._background.astype(np.int16)
        if self.noise:                          # per-frame sensor noise
            frame += self._rng.integers(-self.noise, self.noise + 1, frame.shape, dtype=np.int16)
        frame = np.clip(frame, 0, 255).astype(np.uint8)
        self.truth = self._position(t)
        if self.truth is not None:
            x, y = self.truth
            draw_disc(frame, x, y, 6, (30, 30, 255))      # saturated red halo
            draw_disc(frame, x, y, 2, (220, 220, 255))    # near-white core (camera saturation)
        return True, frame

    # ---- helpers
    def _make_background(self):
        """Light-grey 'whiteboard' with a few NON-laser distractors the detector must ignore."""
        bg = np.full((self.h, self.w, 3), 200, dtype=np.uint8)
        if self.with_distractors:
            bg[60:120, 80:200] = (40, 40, 130)      # dark red marker drawing: too dark (V low)
            bg[300:360, 400:520] = (190, 190, 255)  # pale pink: too unsaturated (S low)
        return bg

    def _position(self, t):
        w, h = self.w, self.h
        cx, cy = w / 2, h / 2
        if self.pattern == "circle":
            a = 2 * math.pi * t / 6.0
            return cx + 0.3 * w * math.cos(a), cy + 0.3 * h * math.sin(a)
        if self.pattern == "lissajous":
            a = 2 * math.pi * t / 8.0
            return cx + 0.35 * w * math.sin(3 * a), cy + 0.35 * h * math.sin(2 * a)
        if self.pattern == "sweep":                  # left <-> right line
            u = (t / 4.0) % 2.0
            u = u if u <= 1 else 2 - u
            return 0.1 * w + 0.8 * w * u, cy
        if self.pattern == "static":
            return cx, cy
        if self.pattern == "blink":                  # circle that disappears 2 s out of every 4 s
            if (t % 4.0) >= 2.0:
                return None
            a = 2 * math.pi * t / 6.0
            return cx + 0.3 * w * math.cos(a), cy + 0.3 * h * math.sin(a)
