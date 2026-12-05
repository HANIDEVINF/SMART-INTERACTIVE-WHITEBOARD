"""Hand / pointer detection.

Method (justification)
----------------------
The presenter holds the remote in the hand and points at the board. Two
segmentation methods are offered:

* ``skin``   - skin-colour segmentation in the YCrCb space. Skin pixels of
               most people fall in a compact (Cr, Cb) box, independently of
               brightness (Y). Works without any accessory.
* ``marker`` - colour-marker segmentation in HSV (e.g. a piece of coloured
               tape on the remote). More robust when the projected image or
               the background contains skin-like colours.

Pipeline (each step written by hand in image_ops.py)
    1. block-average down-scaling (speed + first noise reduction)
    2. colour conversion + thresholding  -> binary mask
    3. restriction to the calibrated board area (optional)
    4. morphological opening / closing   -> noise reduction
    5. connected components              -> blobs
    6. blob selection (size + temporal continuity)
    7. centroid or top-most point        -> pointer position (image coords)
    8. temporal stabilisation: N-frame confirmation, short hold when lost,
       and a One-Euro adaptive low-pass filter (smooth when the hand is
       still, responsive when it moves).

Limits: skin-coloured objects/backgrounds or projected faces, very strong
lighting changes, the hand leaving the camera field, and the presenter's face
when it is inside the board region (mitigated by step 3 and by preferring the
blob closest to the previous position).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

from . import image_ops as ops


@dataclass
class DetectionParams:
    method: str = "skin"            # "skin" | "marker"
    # skin box in the (Cr, Cb) plane (classic values from the literature)
    cr_min: int = 135
    cr_max: int = 173
    cb_min: int = 77
    cb_max: int = 127
    y_min: int = 40                 # ignore very dark pixels
    # colour marker in HSV (default: green tape)
    h_min: int = 40
    h_max: int = 85
    s_min: int = 80
    v_min: int = 60
    downscale: int = 4              # 640x480 -> 160x120
    morph_radius: int = 1
    min_area_ratio: float = 0.002   # min blob size, fraction of the image
    max_area_ratio: float = 0.40
    pointer_mode: str = "centroid"  # "centroid" | "top"
    restrict_to_board: bool = True
    confirm_frames: int = 2         # frames needed before "detected"
    hold_frames: int = 6            # frames kept after the hand is lost
    filter_min_cutoff: float = 1.2  # One-Euro filter parameters
    filter_beta: float = 0.02

    def to_dict(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d: dict) -> "DetectionParams":
        p = cls()
        for k, v in (d or {}).items():
            if hasattr(p, k):
                setattr(p, k, type(getattr(p, k))(v))
        return p


@dataclass
class DetectionResult:
    detected: bool = False                    # stable detection (after confirmation)
    status: str = "none"                      # "tracking" | "lost" | "none"
    point: tuple[float, float] | None = None  # filtered pointer, full-res image coords
    raw_point: tuple[float, float] | None = None
    bbox: tuple[int, int, int, int] | None = None   # x0, y0, x1, y1 (full res)
    area_ratio: float = 0.0
    confidence: float = 0.0
    blobs: int = 0
    mask: np.ndarray | None = field(default=None, repr=False)  # small binary mask
    process_ms: float = 0.0


class _LowPass:
    def __init__(self):
        self.y = None

    def __call__(self, x, alpha):
        self.y = x if self.y is None else alpha * x + (1 - alpha) * self.y
        return self.y


class OneEuroFilter:
    """One-Euro filter (Casiez et al., 2012) for one coordinate.

    The cut-off frequency grows with the speed of the signal: strong
    smoothing (no jitter) when the hand is still, little lag when it moves.
    """

    def __init__(self, min_cutoff=1.2, beta=0.02, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x, self.dx = _LowPass(), _LowPass()
        self.last_t = None
        self.last_x = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self):
        self.x, self.dx = _LowPass(), _LowPass()
        self.last_t = self.last_x = None

    def __call__(self, value, t):
        if self.last_t is None:
            self.last_t, self.last_x = t, value
            self.dx(0.0, 1.0)
            return self.x(value, 1.0)
        dt = max(t - self.last_t, 1e-3)
        dx = (value - self.last_x) / dt
        edx = self.dx(dx, self._alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(edx)
        self.last_t, self.last_x = t, value
        return self.x(value, self._alpha(cutoff, dt))


class HandDetector:
    """Stateful detector: call ``process(frame)`` for each camera frame."""

    def __init__(self, params: DetectionParams | None = None):
        self.params = params or DetectionParams()
        self._roi_poly: np.ndarray | None = None   # board corners (full res)
        self._roi_mask: np.ndarray | None = None
        self._roi_key = None
        self._fx = OneEuroFilter()
        self._fy = OneEuroFilter()
        self._seen = 0
        self._missed = 0
        self._last_small: tuple[float, float] | None = None
        self._last_result = DetectionResult()
        self.set_params(self.params)

    # -- configuration -----------------------------------------------------
    def set_params(self, params: DetectionParams):
        self.params = params
        for f in (self._fx, self._fy):
            f.min_cutoff, f.beta = params.filter_min_cutoff, params.filter_beta
        self._roi_key = None

    def set_board_polygon(self, corners_img: np.ndarray | None):
        """Restrict the search to the calibrated board quadrilateral."""
        self._roi_poly = None if corners_img is None else np.asarray(corners_img, float)
        self._roi_key = None

    # -- segmentation ------------------------------------------------------
    def segment(self, small: np.ndarray) -> np.ndarray:
        """Binary mask of candidate pointer pixels on the down-scaled image."""
        p = self.params
        if p.method == "marker":
            h, s, v = ops.bgr_to_hsv(small)
            mask = ops.hue_in_range(h, p.h_min, p.h_max) & (s >= p.s_min) & (v >= p.v_min)
        else:
            y, cr, cb = ops.bgr_to_ycrcb(small)
            mask = (ops.in_range(cr, p.cr_min, p.cr_max)
                    & ops.in_range(cb, p.cb_min, p.cb_max)
                    & (y >= p.y_min))
        return mask

    def _roi(self, shape, scale):
        if self._roi_poly is None or not self.params.restrict_to_board:
            return None
        key = (shape, scale)
        if self._roi_key != key:
            # enlarge the board quad a little: the hand may stand at the edge
            poly = self._roi_poly / scale
            c = poly.mean(axis=0)
            poly = c + (poly - c) * 1.12
            self._roi_mask = ops.convex_polygon_mask(shape, poly)
            self._roi_key = key
        return self._roi_mask

    # -- main entry point --------------------------------------------------
    def process(self, frame: np.ndarray, keep_mask: bool = False) -> DetectionResult:
        t0 = time.perf_counter()
        p = self.params
        f = max(1, int(p.downscale))
        small = ops.downscale(frame, f)
        mask = self.segment(small)
        roi = self._roi(mask.shape, f)
        if roi is not None:
            mask &= roi
        r = int(p.morph_radius)
        if r > 0:
            mask = ops.closing(ops.opening(mask, r), r)

        n_pix = mask.shape[0] * mask.shape[1]
        comps = ops.connected_components(mask, min_area=max(3, int(p.min_area_ratio * n_pix)))
        comps = [c for c in comps if c.area <= p.max_area_ratio * n_pix]

        best = None
        if comps:
            if self._last_small is None:
                best = comps[0]
            else:
                # prefer big blobs close to the previous position
                lx, ly = self._last_small
                diag = math.hypot(*mask.shape)
                best = max(comps, key=lambda c: c.area / (1.0 + 4.0 * math.hypot(c.cx - lx, c.cy - ly) / diag))

        now = time.perf_counter()
        res = DetectionResult(blobs=len(comps))
        if best is not None:
            if p.pointer_mode == "top":
                sx, sy = best.top
            else:
                sx, sy = best.cx, best.cy
            self._last_small = (best.cx, best.cy)
            raw = ((sx + 0.5) * f, (sy + 0.5) * f)
            self._seen += 1
            self._missed = 0
            res.raw_point = raw
            res.point = (self._fx(raw[0], now), self._fy(raw[1], now))
            res.bbox = (best.x0 * f, best.y0 * f, (best.x1 + 1) * f, (best.y1 + 1) * f)
            res.area_ratio = best.area / n_pix
            # confidence: blob compactness (fill of its bounding box) and
            # dominance over the second blob
            box_area = (best.x1 - best.x0 + 1) * (best.y1 - best.y0 + 1)
            fill = best.area / max(1, box_area)
            dom = 1.0 if len(comps) == 1 else best.area / (best.area + comps[1].area)
            res.confidence = float(min(1.0, 0.5 * fill + 0.5 * dom + 0.1))
            res.detected = self._seen >= p.confirm_frames
            res.status = "tracking" if res.detected else "none"
        else:
            self._missed += 1
            self._seen = 0
            last = self._last_result
            if last.point is not None and self._missed <= p.hold_frames:
                # keep the last position for a few frames (blink tolerance)
                res.point = last.point
                res.detected = True
                res.status = "lost"
                res.confidence = last.confidence * 0.7
            else:
                self._fx.reset()
                self._fy.reset()
                self._last_small = None
        if keep_mask:
            res.mask = mask
        res.process_ms = (time.perf_counter() - t0) * 1000.0
        self._last_result = res
        return res
