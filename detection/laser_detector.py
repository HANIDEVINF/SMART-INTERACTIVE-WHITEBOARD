"""Red laser dot detector built on our own image-processing functions."""
import numpy as np
from core.types import PointerState, Status
from utils.image_processing import red_mask, opening, closing, find_blobs


class LaserDetector:
    def __init__(self, cfg):
        self.cfg = cfg           # read every frame, so GUI sliders act live
        self.last_mask = None    # kept for the debug view

    def _lost(self, t):
        return PointerState(None, None, 0.0, Status.LOST, t)

    def detect(self, frame, timestamp):
        c = self.cfg
        mask = red_mask(frame, c)                    # 1. HSV thresholds (both red ranges)
        mask = opening(mask, c.open_kernel)          # 2. remove isolated noise pixels
        mask = closing(mask, c.close_kernel)         #    fill the saturated core
        self.last_mask = mask
        if int(mask.sum()) > c.max_foreground:       # whole scene red -> unreliable, do not guess
            return self._lost(timestamp)

        best, best_score = None, 0.0
        for blob in find_blobs(mask):                # 3. candidate blobs
            if not (c.min_area <= blob.area <= c.max_area):
                continue                             # 4a. area constraint
            bw = blob.x_max - blob.x_min + 1
            bh = blob.y_max - blob.y_min + 1
            fill = blob.area / (bw * bh)
            aspect = max(bw / bh, bh / bw)
            if fill < c.min_fill or aspect > c.max_aspect:
                continue                             # 4b. shape constraint (a dot is compact & round)
            # confidence: roundness (fill close to pi/4 = 0.785) combined with brightness
            roundness = 1.0 - min(abs(fill - 0.785) / 0.785, 1.0)
            brightness = float(frame[blob.pixels[:, 1], blob.pixels[:, 0]].max(axis=1).mean()) / 255.0
            score = 0.5 * roundness + 0.5 * brightness
            if score > best_score:
                best, best_score = blob, score
        if best is None:
            return self._lost(timestamp)
        return PointerState(best.cx, best.cy, best_score, Status.TRACKING, timestamp)  # 5. centroid
