"""Output interface of the hand-tracking module.

These plain data classes are the *only* thing other modules (the whiteboard,
the demo, the evaluation tool) need to know about. They contain no MediaPipe
or OpenCV objects, so a consumer never depends on the detection library.

Coordinates
-----------
* ``*_px``   : pixels in the processed camera image (x to the right, y down).
* ``*_norm`` : the same point divided by the image width / height (0..1).
* ``world_landmarks`` : metric 3-D coordinates (metres) estimated by the
  landmark model, origin at the hand's geometric centre. Used for gesture
  classification because angles measured there do not depend on the
  orientation of the hand in the image or on its distance to the camera.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import numpy as np

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")


class Gesture(str, Enum):
    OPEN = "OPEN"            # five fingers extended
    CLOSED = "CLOSED"        # fist: no finger extended
    PARTIAL = "PARTIAL"      # 1..4 fingers extended (not a pointing pose)
    POINTING = "POINTING"    # index extended, middle / ring / pinky folded
    UNKNOWN = "UNKNOWN"      # not enough evidence to decide

    def __str__(self) -> str:  # print(Gesture.OPEN) -> OPEN
        return self.value


class TrackStatus(str, Enum):
    TRACKING = "tracking"    # hand seen in the current frame
    HELD = "held"            # hand missed for a few frames, last state kept

    def __str__(self) -> str:
        return self.value


STATUS_DETECTED = "HAND DETECTED"
STATUS_NO_HAND = "NO HAND"


@dataclass
class FingerState:
    name: str
    extended: bool | None    # None = cannot be decided (hidden / ambiguous)
    score: float             # 0 = clearly folded ... 1 = clearly extended
    visible: bool = True     # fingertip inside the image

    def to_dict(self) -> dict:
        return {"name": self.name, "extended": self.extended,
                "score": round(self.score, 3), "visible": self.visible}


@dataclass
class HandState:
    """Everything known about one confirmed hand in the current frame."""
    track_id: int
    status: TrackStatus
    handedness: str                      # "Left" / "Right" as seen by the camera model
    detection_confidence: float          # 0..1 (see docs: handedness score x validation)
    bbox_px: tuple[int, int, int, int]   # x0, y0, x1, y1
    palm_center_px: tuple[float, float]  # smoothed
    index_tip_px: tuple[float, float]    # smoothed pointing position
    palm_center_raw_px: tuple[float, float]
    index_tip_raw_px: tuple[float, float]
    palm_center_norm: tuple[float, float]
    index_tip_norm: tuple[float, float]
    hand_size_px: float                  # apparent palm size in pixels (see landmarks.py)
    landmarks_px: np.ndarray = field(repr=False)          # (21, 3): x px, y px, relative z
    world_landmarks: np.ndarray | None = field(default=None, repr=False)  # (21, 3) metres
    fingers: tuple[FingerState, ...] = ()
    finger_count: int = 0                # stabilised number of extended fingers
    raw_finger_count: int | None = None  # this frame only (None if undecidable)
    gesture: Gesture = Gesture.UNKNOWN   # stabilised gesture
    gesture_confidence: float = 0.0
    raw_gesture: Gesture = Gesture.UNKNOWN
    velocity_px_s: tuple[float, float] = (0.0, 0.0)
    age_frames: int = 0
    frames_since_seen: int = 0

    @property
    def is_held(self) -> bool:
        return self.status == TrackStatus.HELD

    @property
    def is_pointing(self) -> bool:
        return self.gesture == Gesture.POINTING

    def to_dict(self) -> dict:
        r = lambda p: [round(float(v), 2) for v in p]  # noqa: E731
        return {
            "track_id": self.track_id, "status": str(self.status),
            "handedness": self.handedness,
            "detection_confidence": round(self.detection_confidence, 3),
            "bbox_px": list(self.bbox_px),
            "palm_center_px": r(self.palm_center_px), "index_tip_px": r(self.index_tip_px),
            "palm_center_norm": [round(v, 4) for v in self.palm_center_norm],
            "index_tip_norm": [round(v, 4) for v in self.index_tip_norm],
            "hand_size_px": round(self.hand_size_px, 1),
            "fingers": [f.to_dict() for f in self.fingers],
            "finger_count": self.finger_count, "raw_finger_count": self.raw_finger_count,
            "gesture": str(self.gesture), "gesture_confidence": round(self.gesture_confidence, 3),
            "raw_gesture": str(self.raw_gesture),
        }


@dataclass
class RejectedCandidate:
    """A detection from the model that the validation step refused."""
    bbox_px: tuple[int, int, int, int]
    reason: str
    score: float


@dataclass
class FrameResult:
    """Result of ``HandTracker.process`` for one camera frame."""
    frame_index: int
    timestamp_ms: int
    image_size: tuple[int, int]                     # width, height
    hands: list[HandState] = field(default_factory=list)
    faces_px: list[tuple[int, int, int, int]] = field(default_factory=list)
    rejected: list[RejectedCandidate] = field(default_factory=list)
    raw_detections: int = 0                         # hands returned by the model
    inference_ms: float = 0.0                       # MediaPipe hand model only
    total_ms: float = 0.0                           # whole process() call
    primary_hand: str = "any"                       # preference used by .primary

    @property
    def hand_detected(self) -> bool:
        return bool(self.hands)

    @property
    def status(self) -> str:
        return STATUS_DETECTED if self.hands else STATUS_NO_HAND

    @property
    def primary(self) -> HandState | None:
        """The hand the whiteboard should follow (one pointer)."""
        if not self.hands:
            return None
        cands = self.hands
        if self.primary_hand in ("Left", "Right"):
            pref = [h for h in cands if h.handedness == self.primary_hand]
            cands = pref or cands
        # prefer hands seen in this frame, then the oldest track (stable identity)
        return min(cands, key=lambda h: (h.is_held, -h.age_frames, h.track_id))

    def to_dict(self) -> dict:
        return {
            "frame_index": self.frame_index, "timestamp_ms": self.timestamp_ms,
            "image_size": list(self.image_size), "status": self.status,
            "hands": [h.to_dict() for h in self.hands],
            "faces_px": [list(f) for f in self.faces_px],
            "rejected": [{"bbox_px": list(r.bbox_px), "reason": r.reason,
                          "score": round(r.score, 3)} for r in self.rejected],
            "raw_detections": self.raw_detections,
            "inference_ms": round(self.inference_ms, 2), "total_ms": round(self.total_ms, 2),
        }
