"""Optional bridge to the whiteboard application.

``LandmarkPointerDetector`` has the same interface as
``core.detection.HandDetector`` (``set_params``, ``set_board_polygon``,
``process(frame, keep_mask)`` -> ``DetectionResult``), so the application can
use the landmark-based tracker instead of the skin-colour detector without
any other change. It is only used when the detection method
"landmarks" is chosen in Settings -> Detection; the skin / marker methods
are untouched.

The full information (gesture, finger count, all hands) stays available in
``detector.last_frame``.
"""
from __future__ import annotations

import time

import numpy as np

from ..detection import DetectionParams, DetectionResult
from .config import HandTrackingConfig
from .pipeline import HandTracker
from .types import FrameResult, HandState


def _inside(poly: np.ndarray, pt, grow: float = 1.12) -> bool:
    """Point in the (slightly enlarged) convex board quadrilateral."""
    c = poly.mean(axis=0)
    q = c + (poly - c) * grow
    x, y = pt
    sign = 0
    for i in range(len(q)):
        x0, y0 = q[i]
        x1, y1 = q[(i + 1) % len(q)]
        cross = (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)
        if cross != 0:
            s = 1 if cross > 0 else -1
            if sign and s != sign:
                return False
            sign = s
    return True


class LandmarkPointerDetector:
    def __init__(self, params: DetectionParams | None = None,
                 config: HandTrackingConfig | None = None):
        self.config = config or HandTrackingConfig()
        self.params = params or DetectionParams()
        self._tracker = HandTracker(self.config)
        self._poly: np.ndarray | None = None
        self.last_frame: FrameResult | None = None
        self.set_params(self.params)

    def set_params(self, params: DetectionParams):
        self.params = params
        tc = self.config.tracking
        tc.confirm_frames = max(1, int(params.confirm_frames))
        tc.hold_frames = max(0, int(params.hold_frames))

    def set_board_polygon(self, corners_img):
        self._poly = None if corners_img is None else np.asarray(corners_img, float)

    def _pointer(self, hand: HandState):
        # "top" = fingertip pointing, "centroid" = palm centre
        if self.params.pointer_mode == "top":
            return hand.index_tip_px, hand.index_tip_raw_px
        return hand.palm_center_px, hand.palm_center_raw_px

    def process(self, frame: np.ndarray, keep_mask: bool = False) -> DetectionResult:
        t0 = time.perf_counter()
        fr = self._tracker.process(frame)
        self.last_frame = fr
        res = DetectionResult(blobs=len(fr.hands))
        hands = fr.hands
        if self._poly is not None and self.params.restrict_to_board:
            on_board = [h for h in hands if _inside(self._poly, self._pointer(h)[0])]
            hands = on_board
        if hands:
            fr_primary = FrameResult(fr.frame_index, fr.timestamp_ms, fr.image_size, hands=hands,
                                     primary_hand=fr.primary_hand).primary
            point, raw = self._pointer(fr_primary)
            res.detected = True
            res.status = "lost" if fr_primary.is_held else "tracking"
            res.point, res.raw_point = point, raw
            res.bbox = fr_primary.bbox_px
            w, h = fr.image_size
            x0, y0, x1, y1 = fr_primary.bbox_px
            res.area_ratio = (x1 - x0) * (y1 - y0) / float(w * h)
            res.confidence = float(fr_primary.detection_confidence)
        res.process_ms = (time.perf_counter() - t0) * 1000.0
        return res

    def close(self):
        self._tracker.close()
