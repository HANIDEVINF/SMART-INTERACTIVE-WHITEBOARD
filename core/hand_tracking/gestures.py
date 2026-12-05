"""Finger states and gesture classification (hand-written geometry, NumPy only).

Why geometry and not a trained classifier?
    The landmark model already gives 21 anatomical points. Whether a finger is
    extended is a geometric question (is the finger straight, is its tip far
    from the wrist?), so a few interpretable rules are enough, need no training
    data, and every decision can be explained.

Why the *world* landmarks?
    MediaPipe also returns the 21 points in metric 3-D coordinates. Angles
    measured in 3-D do not change when the hand rotates in the image, tilts,
    or moves closer / further, which is exactly the invariance we need.
    The image landmarks are used as a fallback when no world landmarks exist.

Per finger we compute two cues and fuse them into a score in 0..1:
  * bend cue : sum of the bend angles of the two distal joints
               (PIP + DIP for fingers, MCP + IP for the thumb);
               small bend = straight finger;
  * reach cue: fingers - distance tip->wrist / distance PIP->wrist
               (> 1.25 when extended, < 1 when the tip folds back to the palm);
               thumb   - distance from the thumb tip to the closest joint of
               the four other fingers, divided by the palm length
               (small when the thumb is tucked over the fingers in a fist).
score >= extended_above -> extended, <= folded_below -> folded,
in between -> undecided (None).
"""
from __future__ import annotations

import itertools

import numpy as np

from .config import GestureConfig
from .landmarks import (FINGERS, MIDDLE, THUMB, WRIST, HandObservation,
                        joint_angle_deg)
from .types import FINGER_NAMES, FingerState, Gesture


# joints the thumb tip touches when it is folded over the fingers
THUMB_CONTACT_JOINTS = (5, 6, 7, 9, 10, 11, 13, 14, 15, 17, 18, 19)


def _ramp(x: float, lo: float, hi: float) -> float:
    """Linear map lo -> 0, hi -> 1, clipped to [0, 1] (works if lo > hi too)."""
    if hi == lo:
        return float(x >= hi)
    return float(np.clip((x - lo) / (hi - lo), 0.0, 1.0))


def finger_scores(pts: np.ndarray, cfg: GestureConfig) -> list[float]:
    """Extension score (0 folded .. 1 extended) of the 5 fingers.

    ``pts`` is a (21, 3) array, preferably the metric world landmarks.
    """
    wrist = pts[WRIST]
    palm_len = max(np.linalg.norm(pts[MIDDLE[0]] - wrist), 1e-9)
    scores = []

    # thumb --------------------------------------------------------------------
    cmc, mcp, ip, tip = (pts[i] for i in THUMB)
    bend = joint_angle_deg(cmc, mcp, ip) + joint_angle_deg(mcp, ip, tip)
    s_bend = _ramp(bend, cfg.thumb_folded_bend_deg, cfg.thumb_straight_bend_deg)
    # a thumb folded in a fist (or holding the other fingers) touches the
    # index / middle / ring fingers: distance to their MCP, PIP, DIP joints
    near = min(np.linalg.norm(tip - pts[j]) for j in THUMB_CONTACT_JOINTS)
    s_reach = _ramp(near / palm_len, 0.25, 0.55)
    # the reach cue dominates: a tucked thumb can be straight (bend ~ 0)
    scores.append(0.25 * s_bend + 0.75 * s_reach)

    # index, middle, ring, pinky --------------------------------------------------
    for mcp_i, pip_i, dip_i, tip_i in FINGERS[1:]:
        mcp, pip, dip, tip = pts[mcp_i], pts[pip_i], pts[dip_i], pts[tip_i]
        bend = joint_angle_deg(mcp, pip, dip) + joint_angle_deg(pip, dip, tip)
        s_bend = _ramp(bend, cfg.folded_bend_deg, cfg.straight_bend_deg)
        ratio = np.linalg.norm(tip - wrist) / max(np.linalg.norm(pip - wrist), 1e-9)
        s_reach = _ramp(ratio, 0.95, 1.25)
        scores.append(0.6 * s_bend + 0.4 * s_reach)
    return scores


def finger_states(obs: HandObservation, cfg: GestureConfig) -> list[FingerState]:
    pts = obs.world if obs.world is not None else obs.landmarks_px
    scores = finger_scores(np.asarray(pts, dtype=float), cfg)
    visible = obs.fingertip_visible(margin=0.02)
    states = []
    for name, s, vis in zip(FINGER_NAMES, scores, visible):
        if not vis:
            ext = None                   # fingertip cut by the image border
        elif s >= cfg.extended_above:
            ext = True
        elif s <= cfg.folded_below:
            ext = False
        else:
            ext = None
        states.append(FingerState(name, ext, float(s), vis))
    return states


def gesture_from_fingers(extended: tuple[bool, ...]) -> Gesture:
    """Rule table on 5 decided fingers (thumb, index, middle, ring, pinky)."""
    thumb, index, middle, ring, pinky = extended
    n = sum(extended)
    if n == 5:
        return Gesture.OPEN
    if n == 0:
        return Gesture.CLOSED
    if index and not (middle or ring or pinky):
        return Gesture.POINTING          # the thumb may be in or out
    return Gesture.PARTIAL


def classify(states: list[FingerState], hand_size_px: float, detection_conf: float,
             cfg: GestureConfig) -> tuple[Gesture, float, int | None]:
    """Gesture, confidence (0..1) and number of extended fingers for one frame.

    Undecided fingers are handled explicitly: every possible value of the
    undecided fingers is tried; if they all give the same gesture the gesture
    is kept (e.g. POINTING does not depend on the thumb), otherwise UNKNOWN.
    """
    if hand_size_px < cfg.min_hand_size_px:
        return Gesture.UNKNOWN, 0.0, None          # too far: landmarks too coarse
    unknown = [i for i, f in enumerate(states) if f.extended is None]
    if len(unknown) > 2:
        return Gesture.UNKNOWN, 0.0, None
    base = [bool(f.extended) for f in states]
    outcomes = set()
    for combo in itertools.product((False, True), repeat=len(unknown)):
        ext = list(base)
        for i, v in zip(unknown, combo):
            ext[i] = v
        outcomes.add(gesture_from_fingers(tuple(ext)))
    if len(outcomes) != 1:
        return Gesture.UNKNOWN, 0.0, None
    gesture = outcomes.pop()
    count = None if unknown else sum(base)
    # confidence: how far each decided finger score is from the 0.5 boundary,
    # times the detection confidence; undecided fingers lower it.
    certainty = [abs(2.0 * f.score - 1.0) for f in states if f.extended is not None]
    conf = float(np.mean(certainty)) if certainty else 0.0
    conf *= (1.0 - 0.15 * len(unknown)) * detection_conf
    return gesture, float(np.clip(conf, 0.0, 1.0)), count
