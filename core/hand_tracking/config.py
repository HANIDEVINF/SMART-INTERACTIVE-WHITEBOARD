"""Configuration of the hand-tracking module.

Every threshold lives here, grouped by responsibility, so it can be changed
without touching the algorithms. ``HandTrackingConfig.load(path)`` reads a
JSON file (see ``config/hand_tracking.json``); unknown keys are ignored and
missing keys keep their default value.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(PACKAGE_DIR, "models")
HAND_MODEL_FILE = "hand_landmarker.task"
FACE_MODEL_FILE = "blaze_face_short_range.tflite"


@dataclass
class CameraConfig:
    source: str = "0"           # camera index ("0", "1") or a video file path
    width: int = 1280           # requested resolution (the camera may refuse it)
    height: int = 720
    fps: int = 30
    mirror: bool = True         # selfie view: easier for the person in front of a laptop
    backend: str = "auto"       # "auto" | "dshow" | "msmf" | "any"


@dataclass
class DetectorConfig:
    model_path: str = ""        # empty -> models/hand_landmarker.task
    max_hands: int = 2
    # MediaPipe thresholds (see docs/HAND_TRACKING.md):
    min_detection_confidence: float = 0.6   # palm detector score to start a hand
    min_presence_confidence: float = 0.6    # landmark model "a hand is really here"
    min_tracking_confidence: float = 0.5    # below -> re-run the palm detector
    use_gpu: bool = False       # GPU delegate (Linux / macOS only in practice)
    # optional pre-processing for low light: CLAHE on the luminance channel
    enhance_low_light: bool = False
    clahe_clip: float = 2.0


@dataclass
class ValidationConfig:
    min_handedness_score: float = 0.55      # model confidence that it is a (left/right) hand
    anatomy_check: bool = True              # reject skeletons with impossible proportions
    min_hand_size_px: float = 12.0          # palm length below this -> too far, rejected
    face_check: bool = True                 # run a face detector to protect against faces
    face_model_path: str = ""               # empty -> models/blaze_face_short_range.tflite
    face_min_confidence: float = 0.5
    face_every_n_frames: int = 3            # face detection is not needed on every frame
    face_overlap: float = 0.5               # hand box covered by a face box at this ratio...
    near_face_min_score: float = 0.80       # ...needs at least this handedness score


@dataclass
class GestureConfig:
    # finger extension score thresholds (score in 0..1)
    extended_above: float = 0.60
    folded_below: float = 0.40
    # angle model: total bend (PIP + DIP, degrees) for a straight / folded finger
    straight_bend_deg: float = 45.0
    folded_bend_deg: float = 120.0
    # thumb: total bend (MCP + IP) straight / folded
    thumb_straight_bend_deg: float = 35.0
    thumb_folded_bend_deg: float = 85.0
    # gestures are not classified on hands that are too small in the image
    min_hand_size_px: float = 28.0
    # temporal stabilisation
    window: int = 5                 # frames used for the majority vote
    min_votes: int = 3              # votes needed to switch to a new gesture
    hold_ms: float = 400.0          # keep the last reliable gesture this long when UNKNOWN


@dataclass
class TrackingConfig:
    confirm_frames: int = 2         # consecutive frames before a hand is reported
    hold_frames: int = 6            # frames a lost hand is kept (status "held")
    max_match_distance: float = 0.25  # fraction of the image diagonal
    # One-Euro filter (Casiez 2012): smoothing vs. lag
    palm_min_cutoff: float = 1.0
    palm_beta: float = 0.015
    tip_min_cutoff: float = 1.5
    tip_beta: float = 0.02
    primary_hand: str = "any"       # "any" | "Left" | "Right"


@dataclass
class DisplayConfig:
    draw_landmarks: bool = True
    draw_bbox: bool = True
    draw_faces: bool = True
    draw_rejected: bool = True
    draw_trail: bool = True
    trail_length: int = 32
    window_name: str = "Hand tracking - SMART BOARD"


@dataclass
class HandTrackingConfig:
    camera: CameraConfig = field(default_factory=CameraConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    validation: ValidationConfig = field(default_factory=ValidationConfig)
    gesture: GestureConfig = field(default_factory=GestureConfig)
    tracking: TrackingConfig = field(default_factory=TrackingConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)

    # -- model paths -----------------------------------------------------------
    def hand_model_path(self) -> str:
        return self.detector.model_path or os.path.join(MODELS_DIR, HAND_MODEL_FILE)

    def face_model_path(self) -> str:
        return self.validation.face_model_path or os.path.join(MODELS_DIR, FACE_MODEL_FILE)

    # -- (de)serialisation -----------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "HandTrackingConfig":
        cfg = cls()
        for section in fields(cls):
            values = (data or {}).get(section.name) or {}
            target = getattr(cfg, section.name)
            for f in fields(target):
                if f.name in values:
                    default = getattr(target, f.name)
                    value = values[f.name]
                    # keep the declared type (JSON has no int / float distinction)
                    if isinstance(default, bool):
                        value = bool(value)
                    elif isinstance(default, (int, float)) and not isinstance(default, bool):
                        value = type(default)(value)
                    else:
                        value = str(value)
                    setattr(target, f.name, value)
        return cfg

    @classmethod
    def load(cls, path: str | None) -> "HandTrackingConfig":
        if not path or not os.path.exists(path):
            return cls()
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))

    def save(self, path: str):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
