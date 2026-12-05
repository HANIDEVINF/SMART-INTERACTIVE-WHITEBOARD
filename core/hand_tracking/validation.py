"""Validation of hand candidates: keep only real hands.

The palm detector + landmark model already rarely fire on a face, because
they are trained on hand shapes, not on skin colour. Three cheap extra
checks make false positives even less likely:

1. **Hand score** - the handedness score of the landmark model must reach
   ``min_handedness_score``. It is low when the crop does not look like a
   left or a right hand.
2. **Anatomy** - the 21 world landmarks must have human hand proportions
   (palm width / length, length of each finger relative to the palm). A
   skeleton fitted on a non-hand object usually breaks these ratios.
3. **Face guard** - if a face detector finds a face and the candidate box
   lies mostly on that face, the candidate needs a much higher score
   (``near_face_min_score``). A real hand in front of the face is still
   accepted (high score), a face or ear wrongly taken for a palm is not.

Each rejection is returned with its reason so it can be displayed and counted.
"""
from __future__ import annotations

import numpy as np

from .config import ValidationConfig
from .landmarks import FINGERS, INDEX, MIDDLE, PINKY, WRIST, HandObservation, box_overlap_ratio

# generous ranges: they must accept every real hand (children, adults, any
# pose) and only refuse clearly impossible skeletons
PALM_WIDTH_RATIO = (0.30, 1.40)       # |index MCP - pinky MCP| / palm length
FINGER_LENGTH_RATIO = (0.30, 1.80)    # finger chain length / palm length


def anatomy_score(pts: np.ndarray) -> tuple[bool, str]:
    """Check hand proportions on (21, 3) landmarks (world landmarks preferred)."""
    palm_len = np.linalg.norm(pts[MIDDLE[0]] - pts[WRIST])
    if palm_len < 1e-6:
        return False, "degenerate skeleton"
    width = np.linalg.norm(pts[INDEX[0]] - pts[PINKY[0]]) / palm_len
    if not PALM_WIDTH_RATIO[0] <= width <= PALM_WIDTH_RATIO[1]:
        return False, f"palm width ratio {width:.2f}"
    for chain in FINGERS:
        seg = np.linalg.norm(np.diff(pts[list(chain)], axis=0), axis=1).sum() / palm_len
        if not FINGER_LENGTH_RATIO[0] <= seg <= FINGER_LENGTH_RATIO[1]:
            return False, f"finger length ratio {seg:.2f}"
    return True, ""


def validate(obs: HandObservation, faces: list, cfg: ValidationConfig) -> tuple[bool, str]:
    """Return (accepted, reason_if_rejected)."""
    if obs.handedness_score < cfg.min_handedness_score:
        return False, f"low hand score {obs.handedness_score:.2f}"
    if obs.hand_size_px < cfg.min_hand_size_px:
        return False, f"too small ({obs.hand_size_px:.0f}px)"
    if cfg.anatomy_check:
        pts = obs.world if obs.world is not None else obs.landmarks_px
        ok, why = anatomy_score(np.asarray(pts, float))
        if not ok:
            return False, f"anatomy: {why}"
    if faces:
        box = obs.bbox_px
        overlap = max(box_overlap_ratio(box, f) for f in faces)
        if overlap >= cfg.face_overlap and obs.handedness_score < cfg.near_face_min_score:
            return False, f"on a face (overlap {overlap:.0%}, score {obs.handedness_score:.2f})"
    return True, ""
