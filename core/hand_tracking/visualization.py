"""Drawing of the results on the camera image (OpenCV drawing functions)."""
from __future__ import annotations

from collections import defaultdict, deque

import cv2
import numpy as np

from .config import DisplayConfig
from .landmarks import CONNECTIONS, FINGERS, FINGERTIPS, INDEX_TIP
from .types import FrameResult, Gesture, HandState

# BGR colours
GREEN = (80, 200, 60)
RED = (60, 60, 230)
YELLOW = (0, 200, 255)
ORANGE = (0, 140, 255)
WHITE = (255, 255, 255)
GREY = (150, 150, 150)
PANEL = (40, 28, 22)
FACE = (220, 160, 60)

GESTURE_COLOURS = {
    Gesture.OPEN: (80, 200, 60),
    Gesture.CLOSED: (60, 60, 230),
    Gesture.PARTIAL: (0, 200, 255),
    Gesture.POINTING: (230, 110, 170),
    Gesture.UNKNOWN: (150, 150, 150),
}
FINGER_COLOURS = [(0, 140, 255), (230, 110, 170), (80, 200, 60), (230, 200, 60), (200, 80, 220)]
FONT = cv2.FONT_HERSHEY_SIMPLEX


def _text(img, text, org, scale=0.55, colour=WHITE, thick=1, bg=None):
    if bg is not None:
        (tw, th), base = cv2.getTextSize(text, FONT, scale, thick)
        x, y = org
        cv2.rectangle(img, (x - 4, y - th - 5), (x + tw + 4, y + base + 3), bg, -1)
    cv2.putText(img, text, org, FONT, scale, colour, thick, cv2.LINE_AA)


class Visualizer:
    def __init__(self, cfg: DisplayConfig):
        self.cfg = cfg
        self._trails: dict[int, deque] = defaultdict(lambda: deque(maxlen=cfg.trail_length))

    def draw(self, frame: np.ndarray, res: FrameResult, fps: float, extra_lines=()) -> np.ndarray:
        img = frame.copy()
        cfg = self.cfg
        if cfg.draw_faces:
            for (x0, y0, x1, y1) in res.faces_px:
                cv2.rectangle(img, (x0, y0), (x1, y1), FACE, 1, cv2.LINE_AA)
                _text(img, "FACE (not a hand)", (x0, max(14, y0 - 6)), 0.45, FACE)
        if cfg.draw_rejected:
            for r in res.rejected:
                x0, y0, x1, y1 = r.bbox_px
                cv2.rectangle(img, (x0, y0), (x1, y1), RED, 1, cv2.LINE_AA)
                _text(img, f"rejected: {r.reason}", (x0, max(14, y0 - 6)), 0.42, RED)
        alive = set()
        for hand in res.hands:
            alive.add(hand.track_id)
            self._draw_hand(img, hand)
        for tid in list(self._trails):
            if tid not in alive:
                del self._trails[tid]
        self._draw_panel(img, res, fps, extra_lines)
        return img

    def _draw_hand(self, img, hand: HandState):
        cfg = self.cfg
        colour = GESTURE_COLOURS[hand.gesture]
        pts = hand.landmarks_px[:, :2].astype(int)
        held = hand.is_held
        if cfg.draw_landmarks:
            for a, b in CONNECTIONS:
                cv2.line(img, tuple(pts[a]), tuple(pts[b]), GREY if held else WHITE, 2, cv2.LINE_AA)
            for fi, chain in enumerate(FINGERS):
                f = hand.fingers[fi] if hand.fingers else None
                c = FINGER_COLOURS[fi] if (f is None or f.extended) else GREY
                for j in chain:
                    cv2.circle(img, tuple(pts[j]), 4, c, -1, cv2.LINE_AA)
            cv2.circle(img, tuple(pts[0]), 5, WHITE, -1, cv2.LINE_AA)
            for fi, t in enumerate(FINGERTIPS):
                f = hand.fingers[fi] if hand.fingers else None
                if f is not None and f.extended is None:
                    cv2.circle(img, tuple(pts[t]), 8, YELLOW, 1, cv2.LINE_AA)   # undecided
        if cfg.draw_bbox:
            x0, y0, x1, y1 = hand.bbox_px
            cv2.rectangle(img, (x0, y0), (x1, y1), colour, 2, cv2.LINE_AA)
            label = (f"#{hand.track_id} {hand.handedness}  {hand.gesture.value}"
                     f"  {hand.finger_count} finger{'s' if hand.finger_count != 1 else ''}"
                     f"  {hand.gesture_confidence * 100:.0f}%")
            if held:
                label += "  (held)"
            _text(img, label, (x0 + 4, max(18, y0 - 8)), 0.55, WHITE, 1, bg=colour)
        # palm centre (smoothed) and pointing position
        px, py = map(int, hand.palm_center_px)
        cv2.drawMarker(img, (px, py), colour, cv2.MARKER_CROSS, 16, 2, cv2.LINE_AA)
        tx, ty = map(int, hand.index_tip_px)
        cv2.circle(img, (tx, ty), 10, (230, 110, 170), 2, cv2.LINE_AA)
        rx, ry = map(int, hand.landmarks_px[INDEX_TIP, :2])
        cv2.circle(img, (rx, ry), 2, RED, -1)                # raw tip (to see smoothing)
        if cfg.draw_trail:
            trail = self._trails[hand.track_id]
            trail.append((tx, ty))
            for i in range(1, len(trail)):
                cv2.line(img, trail[i - 1], trail[i], (230, 110, 170), 1 + i * 3 // len(trail), cv2.LINE_AA)

    def _draw_panel(self, img, res: FrameResult, fps: float, extra_lines):
        h, w = img.shape[:2]
        detected = res.hand_detected
        lines = [(res.status, GREEN if detected else RED, 0.75, 2)]
        lines.append((f"FPS {fps:5.1f}   model {res.inference_ms:5.1f} ms   total {res.total_ms:5.1f} ms", WHITE, 0.5, 1))
        lines.append((f"hands {len(res.hands)}  raw {res.raw_detections}  faces {len(res.faces_px)}"
                      f"  rejected {len(res.rejected)}", WHITE, 0.5, 1))
        p = res.primary
        if p is not None:
            fingers = " ".join(f"{f.name[0].upper()}{'+' if f.extended else ('?' if f.extended is None else '-')}"
                               for f in p.fingers)
            lines += [
                (f"gesture {p.gesture.value}  ({p.gesture_confidence * 100:.0f}%)   raw {p.raw_gesture.value}",
                 GESTURE_COLOURS[p.gesture], 0.6, 2),
                (f"fingers open {p.finger_count}   [{fingers}]", WHITE, 0.5, 1),
                (f"palm  X {p.palm_center_px[0]:6.1f}  Y {p.palm_center_px[1]:6.1f}", WHITE, 0.5, 1),
                (f"index X {p.index_tip_px[0]:6.1f}  Y {p.index_tip_px[1]:6.1f}", WHITE, 0.5, 1),
                (f"hand score {p.detection_confidence * 100:.0f}%   size {p.hand_size_px:.0f}px", WHITE, 0.5, 1),
            ]
        lines += [(t, YELLOW, 0.5, 1) for t in extra_lines]
        line_h = 24
        panel_h = 14 + line_h * len(lines)
        overlay = img.copy()
        cv2.rectangle(overlay, (8, 8), (min(w - 8, 470), 8 + panel_h), PANEL, -1)
        cv2.addWeighted(overlay, 0.75, img, 0.25, 0, img)
        y = 34
        for text, colour, scale, thick in lines:
            _text(img, text, (18, y), scale, colour, thick)
            y += line_h
