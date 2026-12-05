"""Hand landmark topology (the 21 points of the MediaPipe hand model) and
geometric helpers.

        8   12  16  20          index (5-8), middle (9-12),
        |   |   |   |           ring (13-16), pinky (17-20):
        7   11  15  19            MCP -> PIP -> DIP -> TIP
        |   |   |   |
   4    6   10  14  18          thumb (1-4):
    \\   |   |   |   |             CMC -> MCP -> IP -> TIP
     3  5---9---13--17
      \\ |           /
       2 |          /
        1|         /
          0  (wrist)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

WRIST = 0
THUMB = (1, 2, 3, 4)          # CMC, MCP, IP, TIP
INDEX = (5, 6, 7, 8)          # MCP, PIP, DIP, TIP
MIDDLE = (9, 10, 11, 12)
RING = (13, 14, 15, 16)
PINKY = (17, 18, 19, 20)
FINGERS = (THUMB, INDEX, MIDDLE, RING, PINKY)
FINGERTIPS = (4, 8, 12, 16, 20)
PALM_POINTS = (0, 5, 9, 13, 17)   # wrist + the four finger MCP joints
INDEX_TIP = 8

# skeleton edges, used for drawing
CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
)


@dataclass
class HandObservation:
    """One hand returned by the detector for one frame (before tracking)."""
    landmarks_norm: np.ndarray            # (21, 3) x, y in 0..1 of the image, z relative
    world: np.ndarray | None              # (21, 3) metres
    handedness: str                       # "Left" | "Right"
    handedness_score: float
    image_size: tuple[int, int]           # width, height

    @property
    def landmarks_px(self) -> np.ndarray:
        w, h = self.image_size
        pts = self.landmarks_norm.copy()
        pts[:, 0] *= w
        pts[:, 1] *= h
        pts[:, 2] *= w          # MediaPipe: z uses roughly the same scale as x
        return pts

    @property
    def bbox_px(self) -> tuple[int, int, int, int]:
        p = self.landmarks_px
        w, h = self.image_size
        x0, y0 = np.floor(p[:, :2].min(axis=0)).astype(int)
        x1, y1 = np.ceil(p[:, :2].max(axis=0)).astype(int)
        # small margin: landmarks are joint centres, the skin extends beyond them
        m = int(0.08 * max(x1 - x0, y1 - y0)) + 2
        return (int(max(0, x0 - m)), int(max(0, y0 - m)), int(min(w - 1, x1 + m)), int(min(h - 1, y1 + m)))

    @property
    def palm_center_px(self) -> tuple[float, float]:
        p = self.landmarks_px[list(PALM_POINTS), :2].mean(axis=0)
        return float(p[0]), float(p[1])

    @property
    def index_tip_px(self) -> tuple[float, float]:
        p = self.landmarks_px[INDEX_TIP]
        return float(p[0]), float(p[1])

    @property
    def hand_size_px(self) -> float:
        """Apparent palm size in pixels: the longest of the palm edges
        (wrist-index MCP, wrist-middle MCP, wrist-pinky MCP, index-pinky MCP).
        Does not change when the fingers open or close, and the maximum stays
        meaningful when the palm is seen from the side (foreshortening)."""
        p = self.landmarks_px[:, :2]
        edges = ((WRIST, INDEX[0]), (WRIST, MIDDLE[0]), (WRIST, PINKY[0]), (INDEX[0], PINKY[0]))
        return float(max(np.linalg.norm(p[a] - p[b]) for a, b in edges))

    def fingertip_visible(self, margin: float = 0.0) -> list[bool]:
        """True when the fingertip lies inside the image. The model extrapolates
        landmarks outside the frame when a finger is cut by the border."""
        out = []
        for t in FINGERTIPS:
            x, y = self.landmarks_norm[t, :2]
            out.append(bool(-margin <= x <= 1 + margin and -margin <= y <= 1 + margin))
        return out


def joint_angle_deg(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    """Bend angle at joint ``b`` between segments a->b and b->c.

    0 degrees = the two segments are aligned (straight finger),
    90 degrees = right angle, 180 degrees = folded back completely.
    """
    v1 = b - a
    v2 = c - b
    n1 = np.linalg.norm(v1)
    n2 = np.linalg.norm(v2)
    if n1 < 1e-9 or n2 < 1e-9:
        return 0.0
    cos = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
    return float(np.degrees(np.arccos(cos)))


def box_overlap_ratio(inner, outer) -> float:
    """Fraction of box ``inner`` covered by box ``outer`` (boxes: x0, y0, x1, y1)."""
    ix0, iy0 = max(inner[0], outer[0]), max(inner[1], outer[1])
    ix1, iy1 = min(inner[2], outer[2]), min(inner[3], outer[3])
    inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
    area = max(1, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return inter / area
