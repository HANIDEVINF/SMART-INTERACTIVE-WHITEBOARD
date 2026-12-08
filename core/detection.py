"""Pointer detection: where is the pointer in the camera image?

The pointer is the tip of the index finger. A predefined model (MediaPipe Hand
Landmarker, Google) finds the 21 points of the hand; landmark 8 is the index tip.
Justification: skin-colour segmentation is not reliable under projector light (the
projected picture colours the hand and the board). Everything around the model is
our own code: board restriction, choice of the hand, jump gate, smoothing.

The detector output goes through a tracker (PointerTracker):
    hold the last position a few frames when the pointer is missed (no flicker)
    + jump gate (refuse a one-frame jump far away)
    + One-Euro filter (steady when still, little lag when moving).

Pipeline for one camera frame:  frame -> detector -> tracker -> DetectionResult
(image coordinates; core/calibration.py then maps them to board coordinates).
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass

import numpy as np

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "hand_landmarker.task")
INDEX_TIP = 8                       # MediaPipe landmark number of the index fingertip


# =============================================================================
# Parameters and result
# =============================================================================
@dataclass
class DetectionParams:
    restrict_to_board: bool = True  # search only inside the calibrated board (+ small margin)
    hand_confidence: float = 0.5    # MediaPipe detection / tracking threshold

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict | None) -> "DetectionParams":
        p = cls()
        for k, v in dict(d or {}).items():       # unknown keys (older versions) are ignored
            if hasattr(p, k):
                setattr(p, k, type(getattr(p, k))(v))
        return p


@dataclass
class DetectionResult:
    detected: bool = False                    # a pointer position is available
    status: str = "none"                      # "tracking" | "lost" (held position) | "none"
    point: tuple[float, float] | None = None  # filtered pointer, full-resolution image pixels
    raw_point: tuple[float, float] | None = None   # detector output before the tracker
    bbox: tuple[int, int, int, int] | None = None  # x0, y0, x1, y1 of the hand
    confidence: float = 0.0
    process_ms: float = 0.0
    image_size: tuple[int, int] | None = None # (width, height) of the camera picture
    landmarks: np.ndarray | None = None       # 21 x 3 hand points in image pixels (x, y, z)
    gesture: object = None                    # core.gestures.HandActions (set by the vision thread)


# =============================================================================
# Smoothing: One-Euro filter (Casiez, Roussel, Vogel 2012)
# =============================================================================
class OneEuroFilter:
    """Low-pass filter whose cut-off frequency grows with the speed:
        cutoff = min_cutoff + beta * |speed|
    still pointer  -> low cut-off  -> strong smoothing (no jitter)
    fast pointer   -> high cut-off -> almost no lag."""

    def __init__(self, min_cutoff=1.0, beta=0.05, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    def reset(self):
        self.x = self.dx = self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2.0 * math.pi * cutoff)          # time constant of a 1st-order filter
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, value: float, t: float) -> float:
        if self.t is None:
            self.x, self.dx, self.t = value, 0.0, t
            return value
        dt = max(t - self.t, 1e-3)
        speed = (value - self.x) / dt
        self.dx += self._alpha(self.d_cutoff, dt) * (speed - self.dx)    # smoothed speed
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        self.x += self._alpha(cutoff, dt) * (value - self.x)
        self.t = t
        return self.x


class PointerTracker:
    """Stabilises the detector output (image pixels).

    hold:      after a miss the last position is kept ``hold_frames`` frames (status "lost")
    jump gate: a position suddenly far from the last one is accepted only when
               ``jump_confirm`` frames agree - a hidden fingertip can make the model put the
               tip on the arm for one frame.
    """

    def __init__(self, min_cutoff, beta, hold_frames, jump_px=None, jump_confirm=3):
        self.fx, self.fy = OneEuroFilter(min_cutoff, beta), OneEuroFilter(min_cutoff, beta)
        self.hold_frames, self.jump_px, self.jump_confirm = hold_frames, jump_px, jump_confirm
        self.last = None                 # last filtered position
        self.missed = 0
        self._cand = None                # jump-gate candidate (x, y, count)

    def reset(self):
        self.fx.reset()
        self.fy.reset()
        self.last, self.missed, self._cand = None, 0, None

    def _gate(self, xy):
        if self.jump_px is None or self.last is None:
            return xy
        if math.hypot(xy[0] - self.last[0], xy[1] - self.last[1]) <= self.jump_px:
            self._cand = None
            return xy
        n = 1
        if self._cand and math.hypot(xy[0] - self._cand[0], xy[1] - self._cand[1]) <= 0.35 * self.jump_px:
            n = self._cand[2] + 1
        self._cand = (xy[0], xy[1], n)
        if n >= self.jump_confirm:       # confirmed: the pointer really is over there -> snap
            self._cand = None
            self.fx.reset()
            self.fy.reset()
            return xy
        return None

    def update(self, xy, t):
        """xy: detection (or None). Returns (position or None, status)."""
        if xy is not None:
            xy = self._gate(xy)
        if xy is None:
            self.missed += 1
            if self.last is not None and self.missed <= self.hold_frames:
                return self.last, "lost"
            self.reset()
            return None, "none"
        self.missed = 0
        self.last = (self.fx(xy[0], t), self.fy(xy[1], t))
        return self.last, "tracking"


def _enlarged(poly, margin=0.04):
    """Board corners pushed outwards by ``margin`` so that the board edges stay reachable."""
    c = poly.mean(axis=0)
    return c + (poly - c) * (1.0 + 2.0 * margin)


# =============================================================================
# Index fingertip (MediaPipe hand model + own post-processing)
# =============================================================================
class _MediaPipeHands:
    """Thin wrapper around MediaPipe: RGB picture -> list of (21 x 2 normalised points, score)."""

    def __init__(self, conf):
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except Exception as e:  # noqa: BLE001
            raise RuntimeError("MediaPipe is not installed (python -m pip install mediapipe)") from e
        if not os.path.exists(MODEL_PATH):
            raise RuntimeError(f"hand model missing: {MODEL_PATH}")
        with open(MODEL_PATH, "rb") as fh:      # bytes, not a path: works in any Windows folder name
            base = BaseOptions(model_asset_buffer=fh.read())
        opts = vision.HandLandmarkerOptions(
            base_options=base, running_mode=vision.RunningMode.VIDEO, num_hands=2,
            min_hand_detection_confidence=conf, min_hand_presence_confidence=conf,
            min_tracking_confidence=conf)
        self._lm = vision.HandLandmarker.create_from_options(opts)
        self._mp = mp

    def detect_for_video(self, rgb, ts_ms):
        res = self._lm.detect_for_video(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb), ts_ms)
        out = []
        for i, lms in enumerate(res.hand_landmarks):
            pts = np.array([[p.x, p.y] for p in lms], np.float32)
            depth = np.array([p.z for p in lms], np.float32)     # relative depth (same scale as x)
            score = res.handedness[i][0].score if res.handedness and res.handedness[i] else 1.0
            out.append((pts, float(score), depth))
        return out

    def close(self):
        self._lm.close()


class HandDetector:
    """1. decimate the frame to ~640 px wide and convert BGR -> RGB (speed)
    2. MediaPipe Hand Landmarker in VIDEO mode (it tracks the hand between frames)
    3. index tip = landmark 8, back to full-resolution pixels
    4. keep only tips inside the calibrated board (+4 % margin)
    5. several hands: the one closest to the last pointer, else the most confident
    Limits: the hand must be well visible (not only the fingertip), fast motion blur loses it."""

    WIDTH = 640

    def __init__(self, params: DetectionParams, landmarker=None):
        self.params = params
        self._lm = landmarker if landmarker is not None else _MediaPipeHands(params.hand_confidence)
        self.poly = None
        self._ts = 0
        self.errors = 0

    def set_params(self, params):
        self.params = params

    def set_board_polygon(self, poly):
        self.poly = None if poly is None else _enlarged(np.asarray(poly, float))

    @property
    def failed(self):
        return self.errors >= 5            # the model keeps crashing: the caller stops using it

    def detect(self, frame, prior=None):
        h, w = frame.shape[:2]
        step = max(1, round(w / self.WIDTH))
        rgb = np.ascontiguousarray(frame[::step, ::step, ::-1])          # decimate + BGR -> RGB
        self._ts = max(self._ts + 1, int(time.monotonic() * 1000))       # VIDEO mode: increasing time
        try:
            hands = self._lm.detect_for_video(rgb, self._ts)
            self.errors = 0
        except Exception:  # noqa: BLE001
            self.errors += 1
            return None
        cands = []
        for hand in hands:
            pts, score = hand[0], hand[1]
            depth = hand[2] if len(hand) > 2 else np.zeros(len(pts), np.float32)
            x, y = float(pts[INDEX_TIP][0]) * w, float(pts[INDEX_TIP][1]) * h
            if self.poly is not None and self.params.restrict_to_board and not _inside(self.poly, x, y):
                continue
            px = pts * np.array([w, h], np.float32)
            x0, y0 = px.min(axis=0)
            x1, y1 = px.max(axis=0)
            # 21 points in pixels (x, y, z): used by core/gestures.py to read the fingers
            lm = np.column_stack([px, depth * w]).astype(np.float32)
            cands.append((x, y, score, (int(x0), int(y0), int(x1) + 1, int(y1) + 1), lm))
        if not cands:
            return None
        if prior is not None:
            return min(cands, key=lambda c: math.hypot(c[0] - prior[0], c[1] - prior[1]))
        return max(cands, key=lambda c: c[2])

    def close(self):
        try:
            self._lm.close()
        except Exception:  # noqa: BLE001
            pass


def _inside(poly, x, y) -> bool:
    """Point in convex polygon: same side of every edge (sign of the 2-D cross product)."""
    sign = 0.0
    for i in range(len(poly)):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
        cr = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
        if cr != 0:
            if sign == 0:
                sign = cr
            elif cr * sign < 0:
                return False
    return True


# =============================================================================
# Detector + tracker = what the application uses
# =============================================================================
class PointerDetector:
    """``process(frame)`` once per camera frame -> DetectionResult."""

    def __init__(self, params: DetectionParams | None = None, landmarker=None):
        self.params = params or DetectionParams()
        self._landmarker = landmarker
        self.poly = None
        self.note = ""                         # message for the user (e.g. model missing)
        self._build()

    def _build(self):
        try:
            self.detector = HandDetector(self.params, self._landmarker)
            self.note = ""
        except Exception as e:  # noqa: BLE001
            self.detector = None
            self.note = f"Hand detection unavailable: {e}"
        # smoothing when still, little lag when moving; jump gate = 8 % of a 1280 px picture
        self.tracker = PointerTracker(min_cutoff=1.2, beta=0.05, hold_frames=8, jump_px=120)
        if self.detector is not None:
            self.detector.set_board_polygon(self.poly)

    @property
    def failed(self):
        return bool(getattr(self.detector, "failed", False))

    def set_params(self, params: DetectionParams):
        self.params = params
        if self.detector is not None:
            self.detector.set_params(params)
            self.detector.set_board_polygon(self.poly)

    def set_board_polygon(self, corners_img):
        self.poly = None if corners_img is None else np.asarray(corners_img, float)
        if self.detector is not None:
            self.detector.set_board_polygon(self.poly)

    def close(self):
        if self.detector is not None:
            self.detector.close()

    def process(self, frame: np.ndarray) -> DetectionResult:
        t0 = time.perf_counter()
        found = self.detector.detect(frame, self.tracker.last) if self.detector is not None else None
        point, status = self.tracker.update(found[:2] if found else None, t0)
        res = DetectionResult(status=status, image_size=(frame.shape[1], frame.shape[0]))
        if point is not None:
            res.detected, res.point = True, (float(point[0]), float(point[1]))
        if found:
            res.raw_point, res.confidence, res.bbox = (found[0], found[1]), found[2], found[3]
            res.landmarks = found[4]
        res.process_ms = (time.perf_counter() - t0) * 1000.0
        return res
