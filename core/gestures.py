"""Hand gestures: which fingers are up, then zoom and page navigation.
(Same rules as the friend's project: hand_gestures.py + hand_actions.py.)

Input: the 21 hand points of the detector (pixels, MediaPipe numbering). No Qt, no MediaPipe.

1. Fingers up / down (``finger_scores``). Angles and distance RATIOS only, so the result
   does not depend on the hand size (distance to the camera) or its orientation.
     long finger: angle at the middle joint (PIP)  >= 155 deg  -> straight
                                                    <= 105 deg  -> bent
                  and the tip must be farther from the wrist than the PIP joint
     thumb:       tip far from the index base (>= 0.65 palm size) and thumb straight
2. The finger pattern must be the same 3 frames in a row before it changes (no flicker).
3. Actions (``HandActions``):
     draw      index up ALONE (thumb folded too): the pen writes on the drawing board
     zoom      thumb + index up, the 3 other fingers folded.  Held 0.3 s -> zoom starts;
               the thumb-index distance then drives the zoom:
               scale = distance now / distance when the zoom started
     next      2 fingers up (index + middle), held 0.7 s   -> next page / slide
     previous  3 fingers up (index + middle + ring), held 0.7 s -> previous page / slide
               (the thumb does not count; 1.2 s pause after a page change)

    actions = HandActions()
    a = actions.update(landmarks_or_None, time.monotonic())
    a.draw, a.zoom, a.scale, a.nav ("next" / "previous" once), a.busy (zoom / page gesture in progress)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

NEXT, PREVIOUS = "next", "previous"

# -- finger reading -------------------------------------------------------------------------------
STRAIGHT_DEG = 155.0         # joint angle >= : finger straight
BENT_DEG = 105.0             # joint angle <= : finger bent
THUMB_OPEN_RATIO = 0.65      # distance(thumb tip, index base) / palm size
MIN_CERTAINTY = 0.35         # mean |score| below this: fingers unclear -> no gesture
SWITCH_FRAMES = 3            # same pattern this many frames before it is accepted

# -- actions --------------------------------------------------------------------------------------
NAV_HOLD_S = 0.7             # the navigation gesture must be held this long
NAV_COOLDOWN_S = 1.2         # pause after a page change (no repetition)
NAV_TOLERANCE_S = 0.15       # short loss of the gesture tolerated while holding
DRAW_ON_S, DRAW_OFF_S = 0.08, 0.25   # pen down / pen up delays (a 1-frame flicker does not cut the line)
ZOOM_ENGAGE_S = 0.30         # thumb + index held this long before the zoom starts
ZOOM_RELEASE_S = 0.40        # pose lost longer than this: end of the zoom
ZOOM_PAUSE_S = 0.50          # no click / navigation just after a zoom
PINCH_MIN_REF = 0.35         # avoids a huge ratio when the zoom starts almost pinched
PINCH_SMOOTH = 0.4           # 0..1, bigger = more reactive

# (base MCP, middle joint PIP, tip) of the 4 long fingers
LONG_FINGERS = ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))
FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")


def _dist(p, a, b):
    return float(np.linalg.norm(p[a] - p[b]))


def _angle(p, a, b, c):
    """Angle (degrees) at point b between b->a and b->c. 180 = straight."""
    v1, v2 = p[a] - p[b], p[c] - p[b]
    n = np.linalg.norm(v1) * np.linalg.norm(v2)
    if n < 1e-9:
        return 0.0
    return float(np.degrees(np.arccos(np.clip(np.dot(v1, v2) / n, -1.0, 1.0))))


def palm_size(p):
    """Hand scale: mean distance wrist -> bases of index, middle, ring."""
    return max((_dist(p, 0, 5) + _dist(p, 0, 9) + _dist(p, 0, 13)) / 3.0, 1e-6)


def _angle_score(angle):
    """Angle -> score in [-1, 1]: +1 straight, -1 bent, ~0 unclear."""
    mid, half = (STRAIGHT_DEG + BENT_DEG) / 2, (STRAIGHT_DEG - BENT_DEG) / 2
    return float(np.clip((angle - mid) / half, -1.0, 1.0))


def finger_scores(p):
    """Score of each finger (thumb, index, middle, ring, pinky): > 0 = up."""
    p = np.asarray(p, np.float32)
    palm = palm_size(p)
    gap = float(np.clip((_dist(p, 4, 5) / palm - THUMB_OPEN_RATIO) / 0.25, -1, 1))
    scores = [min(gap, _angle_score(_angle(p, 2, 3, 4)))]
    for mcp, pip, tip in LONG_FINGERS:
        s = _angle_score(_angle(p, mcp, pip, tip))
        if _dist(p, tip, 0) < _dist(p, pip, 0):          # tip folded back towards the wrist
            s = min(s, -0.3)
        scores.append(s)
    return np.array(scores, np.float32)


def read_hand(p):
    """-> (fingers up as a tuple of 5 booleans or None when unclear, pinch = thumb-index / palm)."""
    scores = finger_scores(p)
    pinch = _dist(np.asarray(p, np.float32), 4, 8) / palm_size(np.asarray(p, np.float32))
    if float(np.mean(np.abs(scores))) < MIN_CERTAINTY:
        return None, pinch
    return tuple(bool(s > 0) for s in scores), pinch


def poses(fingers):
    """(draw pose, zoom pose, navigation pose) for a finger pattern."""
    if fingers is None:
        return False, False, None
    thumb, index, middle, ring, pinky = fingers
    draw = fingers == (False, True, False, False, False)
    zoom = fingers == (True, True, False, False, False)
    nav = None
    if index and middle and not pinky:                    # the thumb does not count
        nav = PREVIOUS if ring else NEXT
    return draw, zoom, nav


class Debounce:
    """Stable boolean: becomes True after ``on_s`` of true condition, False after ``off_s``."""

    def __init__(self, on_s=0.0, off_s=0.2):
        self.on_s, self.off_s = on_s, off_s
        self.reset()

    def reset(self):
        self.state, self._since = False, None

    def update(self, cond, t):
        if cond == self.state:
            self._since = None
        else:
            if self._since is None:
                self._since = t
            if t - self._since >= (self.on_s if cond else self.off_s):
                self.state, self._since = cond, None
        return self.state


@dataclass
class Actions:
    fingers: tuple | None = None   # stable finger pattern (thumb, index, middle, ring, pinky)
    draw: bool = False             # index alone: the pen writes
    zoom: bool = False             # zoom in progress
    zoom_start: bool = False       # True once, when the zoom starts
    scale: float = 1.0             # thumb-index distance / distance at the start of the zoom
    nav: str | None = None         # NEXT / PREVIOUS, once per gesture
    nav_pose: str | None = None    # navigation gesture being held
    nav_progress: float = 0.0      # 0..1 while it is held
    busy: bool = False             # zoom / navigation in progress

    def label(self) -> str:
        """Short text for the cursor and the camera window."""
        if self.zoom:
            return f"Zoom ×{self.scale:.2f}"
        if self.nav_pose:
            return ("Next" if self.nav_pose == NEXT else "Previous") + f" {self.nav_progress * 100:.0f}%"
        return ""


class HandActions:
    def __init__(self, hold_s=NAV_HOLD_S, cooldown_s=NAV_COOLDOWN_S):
        self.hold_s, self.cooldown_s = hold_s, cooldown_s
        self.d_zoom = Debounce(ZOOM_ENGAGE_S, ZOOM_RELEASE_S)
        self.d_draw = Debounce(DRAW_ON_S, DRAW_OFF_S)
        self.reset()

    def reset(self):
        self.d_zoom.reset()
        self.d_draw.reset()
        self.fingers = None
        self._cand, self._cand_n = None, 0
        self._pinch = self._ref = None
        self._zoom_end = -1e9
        self._pose = self._start = None
        self._seen = self._ready = -1e9
        self._fired = False

    def _stable(self, fingers):
        """The pattern changes only after SWITCH_FRAMES identical frames."""
        if fingers == self.fingers:
            self._cand, self._cand_n = None, 0
            return self.fingers
        if fingers == self._cand:
            self._cand_n += 1
        else:
            self._cand, self._cand_n = fingers, 1
        if self._cand_n >= SWITCH_FRAMES:
            self.fingers, self._cand, self._cand_n = fingers, None, 0
        return self.fingers

    def _navigation(self, pose, t):
        if pose != self._pose:
            if pose is None and self._pose is not None and t - self._seen < NAV_TOLERANCE_S:
                pass                                       # short loss: keep the pose
            else:
                self._pose, self._start, self._fired = pose, t, False
        if pose is not None:
            self._seen = t
        if self._pose is None or self._fired:
            return None, self._pose, 0.0
        start = max(self._start, self._ready)              # the hold counts after the cooldown
        progress = min(max((t - start) / self.hold_s, 0.0), 1.0)
        if progress >= 1.0:
            self._fired, self._ready = True, t + self.cooldown_s
            return self._pose, self._pose, 1.0
        return None, self._pose, progress

    def update(self, landmarks, t):
        """landmarks: 21 x 2 or 21 x 3 points (pixels) of the tracked hand, or None (no hand)."""
        if landmarks is None:
            fingers, pinch = None, None
        else:
            fingers, pinch = read_hand(landmarks)
        fingers = self._stable(fingers)
        if pinch is not None:
            self._pinch = pinch if self._pinch is None else (1 - PINCH_SMOOTH) * self._pinch + PINCH_SMOOTH * pinch
        pose_draw, pose_zoom, pose_nav = poses(fingers)

        before = self.d_zoom.state
        zoom = self.d_zoom.update(pose_zoom, t)
        a = Actions(fingers=fingers, zoom=zoom)
        a.draw = self.d_draw.update(pose_draw and not zoom, t)
        if zoom and not before:
            a.zoom_start = True
            self._ref = max(self._pinch or 1.0, PINCH_MIN_REF)
        if before and not zoom:
            self._zoom_end = t
        if zoom and self._ref:
            a.scale = max(self._pinch, 1e-3) / self._ref
        after_zoom = t - self._zoom_end < ZOOM_PAUSE_S
        if zoom or after_zoom:                             # no navigation during / just after a zoom
            pose_nav = None
        a.nav, a.nav_pose, a.nav_progress = self._navigation(pose_nav, t)
        a.busy = zoom or after_zoom or a.nav_pose is not None
        return a
