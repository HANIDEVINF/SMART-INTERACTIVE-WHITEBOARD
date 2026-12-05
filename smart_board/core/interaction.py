"""Interaction logic between detection, calibration and the interface.

* turns a detection result (image coordinates) into a pointer position on the
  board (calibration homography), then into normalised [0, 1] coordinates
  that the interface scales to the window showing the board;
* turns a remote action into a click request (left / right) at the current
  pointer position;
* keeps the current interaction mode for the status panel.
"""
from __future__ import annotations

import time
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
    def __init__(self, calibration: Calibration):
        self.calibration = calibration
        self.pointer = PointerState()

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
        self.pointer = p
        return p

    def click_for(self, action: RemoteAction, source: str = "remote") -> ClickRequest | None:
        """A remote button -> click at the pointer position (None if no pointer)."""
        if not self.pointer.visible or self.pointer.norm_xy is None:
            return None
        return ClickRequest(action.click, self.pointer.norm_xy, action, source)
