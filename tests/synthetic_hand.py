"""Synthetic 3-D hand skeleton (forward kinematics) for unit tests.

It builds the 21 landmarks of a hand from joint flexion angles, so the
gesture classifier can be tested on known poses, under any rotation, scale
and noise, without a camera. This tests the *classification rules*, not the
neural detector (that one is tested on real images / recordings).
"""
from __future__ import annotations

import numpy as np

# finger base (MCP) positions in the palm plane (metres) and segment lengths
_MCP = {
    "index": (-0.025, 0.085), "middle": (0.0, 0.090),
    "ring": (0.020, 0.085), "pinky": (0.038, 0.075),
}
_SEGMENTS = {
    "index": (0.040, 0.025, 0.020), "middle": (0.045, 0.028, 0.022),
    "ring": (0.042, 0.026, 0.020), "pinky": (0.032, 0.020, 0.018),
}
EXTENDED = (5.0, 5.0, 5.0)        # MCP, PIP, DIP flexion in degrees
FOLDED = (80.0, 100.0, 60.0)


def _rot_x(deg):
    a = np.radians(deg)
    return np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])


def _chain(origin, direction, lengths, flexions, axis_rot):
    """Successive segments; each joint bends the direction by its flexion."""
    pts, p, d = [], np.asarray(origin, float), np.asarray(direction, float)
    for length, flex in zip(lengths, flexions):
        d = axis_rot(flex) @ d
        p = p + length * d
        pts.append(p.copy())
    return pts


def hand_pose(fingers: dict[str, bool], thumb_extended: bool) -> np.ndarray:
    """(21, 3) landmarks, palm in the x-y plane, fingers along +y, palm facing -z."""
    pts = np.zeros((21, 3))
    # thumb
    if thumb_extended:
        cmc = np.array([-0.020, 0.025, 0.0])
        d = np.array([-0.55, 0.83, 0.0])
        chain = [cmc]
        p = cmc
        for length in (0.040, 0.032, 0.026):
            p = p + length * d
            chain.append(p.copy())
        pts[1:5] = chain
    elif not any(fingers.values()):
        # fist: thumb folded over the middle phalanges of the fingers
        pts[1] = (-0.020, 0.025, 0.0)
        pts[2] = (-0.040, 0.055, -0.012)
        pts[3] = (-0.025, 0.075, -0.035)
        pts[4] = (-0.002, 0.082, -0.050)
    else:
        # thumb folded into the palm, its tip near the ring / pinky base
        pts[1] = (-0.020, 0.025, 0.0)
        pts[2] = (-0.035, 0.050, -0.010)
        pts[3] = (-0.010, 0.065, -0.020)
        pts[4] = (0.018, 0.072, -0.018)
    base = {"index": 5, "middle": 9, "ring": 13, "pinky": 17}
    for name, i in base.items():
        x, y = _MCP[name]
        pts[i] = (x, y, 0.0)
        flex = EXTENDED if fingers[name] else FOLDED
        # positive flexion around -x bends the finger toward -z (palm side)
        chain = _chain(pts[i], (0, 1, 0), _SEGMENTS[name], flex, lambda a: _rot_x(-a))
        pts[i + 1:i + 4] = chain
    return pts


GESTURE_POSES = {
    "OPEN": (dict(index=True, middle=True, ring=True, pinky=True), True),
    "CLOSED": (dict(index=False, middle=False, ring=False, pinky=False), False),
    "POINTING": (dict(index=True, middle=False, ring=False, pinky=False), False),
    "POINTING_THUMB_OUT": (dict(index=True, middle=False, ring=False, pinky=False), True),
    "PARTIAL_V": (dict(index=True, middle=True, ring=False, pinky=False), False),
    "PARTIAL_THUMB": (dict(index=False, middle=False, ring=False, pinky=False), True),
    "PARTIAL_3": (dict(index=True, middle=True, ring=True, pinky=False), False),
    "PARTIAL_PINKY": (dict(index=False, middle=False, ring=False, pinky=True), False),
}


def random_rotation(rng: np.random.Generator) -> np.ndarray:
    """Uniform random 3-D rotation (QR decomposition of a Gaussian matrix)."""
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q *= np.sign(np.diag(r))
    if np.linalg.det(q) < 0:
        q[:, 0] *= -1
    return q


def to_image(world: np.ndarray, center=(0.5, 0.5), scale=2.5) -> np.ndarray:
    """Orthographic projection to normalised image coordinates (y down)."""
    c = world - world.mean(axis=0)
    out = np.zeros_like(world)
    out[:, 0] = center[0] + scale * c[:, 0]
    out[:, 1] = center[1] - scale * c[:, 1]
    out[:, 2] = scale * c[:, 2]
    return out
