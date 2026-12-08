"""Interaction logic between detection, calibration and the interface.

* turns a detection result (image coordinates) into a pointer position on the
  board (calibration homography), then into normalised [0, 1] coordinates
  that the interface scales to the window showing the board;
* turns a remote action into a click request (left / right) at the current
  pointer position;
* keeps the current interaction mode for the status panel.
"""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass

from .calibration import Calibration
from .detection import DetectionResult
from .remote import RemoteAction


@dataclass
class PointerState:
    visible: bool = False
    status: str = "none"                       # tracking | lost | none
    image_xy: tuple | None = None              # camera image coordinates
    board_xy: tuple | None = None              # board frame (board pixels)
    board_cm: tuple | None = None              # board frame (cm)
    norm_xy: tuple | None = None               # 0..1 on the board
    inside: bool = False                       # pointer on the board surface
    confidence: float = 0.0
    timestamp: float = 0.0


@dataclass
class ClickRequest:
    button: str             # "left" | "right"
    norm_xy: tuple          # where to click, normalised board coordinates
    action: RemoteAction
    source: str             # "remote" | "mouse-simulation"


class InteractionController:
    # Click stabilisation: pressing a remote button shakes the hand a few pixels just before
    # the key event arrives, so a click uses where the pointer was CLICK_LOOKBACK_S earlier,
    # unless the pointer travelled more than CLICK_MAX_MOVE (fraction of the board) since then
    # (a deliberate fast move: the current position is then the right one).
    CLICK_LOOKBACK_S = 0.10
    CLICK_MAX_MOVE = 0.06

    def __init__(self, calibration: Calibration):
        self.calibration = calibration
        self.pointer = PointerState()
        self.history: deque = deque(maxlen=90)     # (time, norm_xy) of tracked positions
        # drawing board only: before calibration the whole camera picture is the screen,
        # so the hand can draw without calibrating (set by the interface for that screen)
        self.whole_picture_if_uncalibrated = False

    def update_pointer(self, res: DetectionResult) -> PointerState:
        p = PointerState(status=res.status, confidence=res.confidence, timestamp=time.time())
        if res.detected and res.point is not None:
            p.image_xy = res.point
            if self.calibration.valid:
                bx, by = self.calibration.image_to_board(res.point)
                w, h = self.calibration.board_px
                p.board_xy = (bx, by)
                p.board_cm = self.calibration.board_to_cm((bx, by))
                p.norm_xy = (bx / w, by / h)
                p.inside = 0 <= p.norm_xy[0] <= 1 and 0 <= p.norm_xy[1] <= 1
                p.visible = p.inside
            elif res.image_size and self.whole_picture_if_uncalibrated:
                # not calibrated, on the drawing board (as in the friend's version): the whole
                # camera picture is the screen, so the hand draws without a calibration
                w, h = res.image_size
                p.norm_xy = (min(max(res.point[0] / w, 0.0), 1.0), min(max(res.point[1] / h, 0.0), 1.0))
                p.inside = p.visible = True
        if p.visible and p.status == "tracking":
            self.history.append((p.timestamp, p.norm_xy))
        elif not p.visible:
            self.history.clear()                   # the hand left: never click at an old place
        self.pointer = p
        return p

    def click_position(self, now: float | None = None):
        """Normalised board position for a click made now (see CLICK_LOOKBACK_S)."""
        cur = self.pointer.norm_xy
        if cur is None or not self.history:
            return cur
        t_ref = (time.time() if now is None else now) - self.CLICK_LOOKBACK_S
        t, past = min(self.history, key=lambda e: abs(e[0] - t_ref))
        if abs(t - t_ref) > 0.15 or math.hypot(cur[0] - past[0], cur[1] - past[1]) > self.CLICK_MAX_MOVE:
            return cur
        return past

    def click_for(self, action: RemoteAction, source: str = "remote") -> ClickRequest | None:
        """A remote button -> click at the pointer position (None if no pointer)."""
        if not self.pointer.visible or self.pointer.norm_xy is None:
            return None
        return ClickRequest(action.click, self.click_position(), action, source)
