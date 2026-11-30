"""Colour-marker detector.

Pipeline (each step is a separate, testable function):

    BGR frame
      -> HSV conversion            (manual, NumPy)
      -> HSV range threshold       (manual, NumPy, hue wrap-around aware)
      -> morphological opening     (manual, NumPy)  -- despeckle
      -> connected-component labelling (OpenCV, justified in components.py)
      -> area filtering            (manual)
      -> centroid / bbox           (manual, NumPy moments)
      -> best-blob selection       (score = size x compactness x
                                    closeness to the previous detection)

The detector returns the centroid of the best blob in *camera pixel*
coordinates, or None when no valid marker is present.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import time

import numpy as np

from detection.components import analyse_components
from detection.morphology import morphological_open
from detection.segmentation import color_mask, frame_to_hsv


@dataclass
class Detection:
    """A single marker detection in camera-image coordinates."""
    x: float
    y: float
    area: int
    bbox: tuple[int, int, int, int]


class ColorDetector:
    """HSV-based coloured-marker detector with configurable thresholds."""

    def __init__(self, hsv_ranges: dict, min_area: int = 400,
                 max_area_ratio: float = 0.25, downscale: Optional[int] = None,
                 target_width: int = 640):
        self.hsv_ranges = dict(hsv_ranges)
        self.min_area = int(min_area)
        self.max_area_ratio = float(max_area_ratio)
        # Detection runs on a sub-sampled image: the manual NumPy HSV
        # conversion costs ~100 ms at 1280x720 but ~20 ms at 640x360, and a
        # marker is still hundreds of pixels wide after halving.
        # downscale=None -> automatic (keep width near ``target_width``).
        self.downscale = downscale
        self.target_width = int(target_width)
        # Temporal hint for blob selection (full-resolution camera px).
        self._last_xy: Optional[tuple[float, float]] = None
        self._last_t: float = 0.0
        self.hint_timeout = 0.7        # s: how long the hint stays valid
        self.hint_radius = 150.0       # px: Gaussian width of the continuity prior

    def stride_for(self, frame: np.ndarray) -> int:
        """Sub-sampling step used for ``frame`` (1 = full resolution)."""
        if self.downscale:
            return max(1, int(self.downscale))
        return max(1, int(frame.shape[1] // self.target_width))

    # -- configuration -----------------------------------------------------

    def update_ranges(self, hsv_ranges: dict) -> None:
        self.hsv_ranges = dict(hsv_ranges)

    # -- pipeline ----------------------------------------------------------

    def detect(self, frame: np.ndarray) -> Optional[Detection]:
        """Run the full pipeline on a BGR frame.

        Returns a Detection for the largest valid blob, or None.
        """
        if frame is None or frame.size == 0:
            return None

        step = self.stride_for(frame)
        small = frame[::step, ::step] if step > 1 else frame   # stride sampling
        # Areas shrink with the square of the step: scale the thresholds.
        min_area = max(1, int(round(self.min_area / (step * step))))

        hsv = frame_to_hsv(small)
        r = self.hsv_ranges
        mask = color_mask(hsv,
                          r["h_min"], r["h_max"],
                          r["s_min"], r["s_max"],
                          r["v_min"], r["v_max"])
        if not mask.any():
            return None

        # Remove salt-and-pepper noise before labelling.
        mask = morphological_open(mask, kernel_size=3)
        if not mask.any():
            return None

        max_area = int(mask.shape[0] * mask.shape[1] * self.max_area_ratio)
        blobs = analyse_components(mask, min_area=min_area,
                                   max_area=max_area)
        if not blobs:
            return None

        best = self._select_blob(blobs, step)
        cx, cy = best["centroid"]
        x0, y0, x1, y1 = best["bbox"]
        # Back to full-resolution camera pixels.
        self._last_xy, self._last_t = (cx * step, cy * step), time.time()
        return Detection(x=cx * step, y=cy * step,
                         area=int(best["area"] * step * step),
                         bbox=(x0 * step, y0 * step, x1 * step, y1 * step))

    def _select_blob(self, blobs: list[dict], step: int) -> dict:
        """Pick the blob most likely to be the marker.

        "Largest area" alone is fragile: a bigger patch of the same colour
        elsewhere (a green slide on the projected image, a shirt, a
        window) would steal the pointer.  Each candidate gets a score

            score = sqrt(area) * (0.5 + fill) * (0.5 + roundness) * near

        * fill      = area / bounding-box area  (disc ~0.78, thin streak ~0.2)
        * roundness = short side / long side of the bounding box
        * near      = exp(-(d / hint_radius)^2), d = distance to the last
                      detection if it is recent, otherwise 1.

        With a single blob, or no history, this reduces to the old
        behaviour (largest compact blob).
        """
        if len(blobs) == 1:
            return blobs[0]
        hint = None
        if self._last_xy is not None and \
                time.time() - self._last_t < self.hint_timeout:
            hint = self._last_xy
        best, best_score = blobs[0], -1.0
        for b in blobs:
            x0, y0, x1, y1 = b["bbox"]
            bw, bh = x1 - x0 + 1, y1 - y0 + 1
            fill = b["area"] / float(bw * bh)
            roundness = min(bw, bh) / float(max(bw, bh))
            near = 1.0
            if hint is not None:
                cx, cy = b["centroid"]
                d = np.hypot(cx * step - hint[0], cy * step - hint[1])
                near = float(np.exp(-(d / self.hint_radius) ** 2))
            score = np.sqrt(b["area"]) * (0.5 + fill) * (0.5 + roundness) * near
            if score > best_score:
                best, best_score = b, score
        return best

    def detect_debug(self, frame: np.ndarray):
        """Like detect() but also returns intermediate images for the
        camera debug viewer: (mask, blobs)."""
        if frame is None or frame.size == 0:
            return None, []
        hsv = frame_to_hsv(frame)
        r = self.hsv_ranges
        mask = color_mask(hsv, r["h_min"], r["h_max"],
                          r["s_min"], r["s_max"], r["v_min"], r["v_max"])
        mask = morphological_open(mask, kernel_size=3)
        max_area = int(mask.shape[0] * mask.shape[1] * self.max_area_ratio)
        blobs = analyse_components(mask, min_area=self.min_area,
                                   max_area=max_area)
        return mask, blobs
