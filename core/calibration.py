"""Camera calibration and image -> board coordinate mapping.

Coordinate systems
------------------
* image frame : pixels of the camera image, origin top-left, x right, y down.
* board frame : world frame attached to the upper-left corner of the board
                (projected area). x to the right, y downwards. Units are
                "board pixels" = pixels of the projected interface, so a board
                point can be used directly as a screen position. The physical
                size (cm) is kept as well to report metric coordinates.

The board is planar, so the image -> board relation is a homography H
(3x3, 8 degrees of freedom):   [u v 1]^T ~ H [x y 1]^T

H is estimated with the normalised Direct Linear Transform (Hartley):
each correspondence gives two linear equations in the 9 entries of H; the
solution is the right singular vector of the smallest singular value.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field

import numpy as np

from . import image_ops as ops

CORNER_NAMES = ("Top-left", "Top-right", "Bottom-right", "Bottom-left")


# ---------------------------------------------------------------------------
# Homography estimation
# ---------------------------------------------------------------------------
def _normalisation(pts: np.ndarray) -> np.ndarray:
    """Similarity T so that the points have centroid 0 and mean distance sqrt(2)."""
    c = pts.mean(axis=0)
    d = np.sqrt(((pts - c) ** 2).sum(axis=1)).mean()
    s = math.sqrt(2) / d if d > 0 else 1.0
    return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]], dtype=float)


def compute_homography(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Estimate H such that dst ~ H src  (needs >= 4 non-collinear points)."""
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    if len(src) < 4 or len(src) != len(dst):
        raise ValueError("at least 4 point correspondences are required")
    ts, td = _normalisation(src), _normalisation(dst)
    s = (ts @ np.c_[src, np.ones(len(src))].T).T
    d = (td @ np.c_[dst, np.ones(len(dst))].T).T
    rows = []
    for (x, y, _), (u, v, _) in zip(s, d):
        rows.append([-x, -y, -1, 0, 0, 0, u * x, u * y, u])
        rows.append([0, 0, 0, -x, -y, -1, v * x, v * y, v])
    a = np.array(rows)
    _, _, vt = np.linalg.svd(a)
    hn = vt[-1].reshape(3, 3)
    h = np.linalg.inv(td) @ hn @ ts          # undo the normalisations
    return h / h[2, 2]


def apply_homography(h: np.ndarray, pts) -> np.ndarray:
    """Map an (N, 2) array (or a single point) through H (homogeneous divide)."""
    p = np.atleast_2d(np.asarray(pts, float))
    q = (h @ np.c_[p, np.ones(len(p))].T).T
    q = q[:, :2] / q[:, 2:3]
    return q


# ---------------------------------------------------------------------------
# Quadrilateral checks
# ---------------------------------------------------------------------------
def quad_problems(pts: np.ndarray, min_area: float = 400.0) -> list[str]:
    """Return a list of reasons why 4 corners cannot form a valid board."""
    pts = np.asarray(pts, float)
    problems = []
    if len(pts) != 4:
        return ["4 corners are required"]
    crosses = []
    for i in range(4):
        a, b, c = pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]
        ab, bc = b - a, c - b
        crosses.append(ab[0] * bc[1] - ab[1] * bc[0])
    if not (all(c > 0 for c in crosses) or all(c < 0 for c in crosses)):
        problems.append("corners do not form a convex quadrilateral (check the order)")
    x, y = pts[:, 0], pts[:, 1]
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    if area < min_area:
        problems.append("board area is too small in the image")
    return problems


# ---------------------------------------------------------------------------
# Automatic board detection
# ---------------------------------------------------------------------------
def detect_board_corners(frame: np.ndarray, downscale: int = 4) -> np.ndarray | None:
    """Find the 4 corners of the brightest large quadrilateral (projected white
    screen / board) in the image.

    1. grey level + Otsu threshold (computed by hand)
    2. opening/closing to clean the mask
    3. largest connected component
    4. corners = extreme points of x+y and x-y over the component's run ends
       (top-left minimises x+y, bottom-right maximises it, top-right maximises
       x-y, bottom-left minimises it).
    """
    small = ops.downscale(frame, downscale)
    gray = ops.bgr_to_gray(small)
    t = ops.otsu_threshold(gray)
    mask = gray > t
    mask = ops.closing(ops.opening(mask, 1), 2)
    comps = ops.connected_components(mask, min_area=int(0.03 * mask.size))
    if not comps:
        return None
    runs = np.array(comps[0].runs, dtype=float)          # (y, c0, c1)
    xs = np.r_[runs[:, 1], runs[:, 2] - 1]
    ys = np.r_[runs[:, 0], runs[:, 0]]
    s, d = xs + ys, xs - ys
    idx = [np.argmin(s), np.argmax(d), np.argmax(s), np.argmin(d)]
    corners = np.array([[xs[i], ys[i]] for i in idx]) + 0.5
    corners *= downscale
    if quad_problems(corners):
        return None
    return corners


# ---------------------------------------------------------------------------
# Calibration object
# ---------------------------------------------------------------------------
@dataclass
class Calibration:
    image_corners: np.ndarray | None = None    # 4x2, order TL, TR, BR, BL
    board_px: tuple[int, int] = (1920, 1080)   # target rectangle (projected UI)
    board_cm: tuple[float, float] = (200.0, 120.0)
    image_size: tuple[int, int] = (640, 480)
    H: np.ndarray | None = None                # image -> board px
    H_inv: np.ndarray | None = None            # board px -> image
    check_points: list = field(default_factory=list)   # extra (img, board) pairs
    metrics: dict = field(default_factory=dict)
    saved_at: float | None = None

    @property
    def valid(self) -> bool:
        return self.H is not None

    def board_rect(self) -> np.ndarray:
        w, h = self.board_px
        return np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=float)

    # -- estimation --------------------------------------------------------
    def compute(self, image_corners, board_px=None, check_points=None) -> dict:
        """Estimate H from the 4 corners (+ optional check points) and validate."""
        pts = np.asarray(image_corners, float)
        problems = quad_problems(pts)
        if problems:
            raise ValueError("; ".join(problems))
        if board_px:
            self.board_px = (int(board_px[0]), int(board_px[1]))
        self.image_corners = pts
        self.check_points = list(check_points or [])
        self.H = compute_homography(pts, self.board_rect())
        self.H_inv = np.linalg.inv(self.H)
        self.metrics = self.validate()
        return self.metrics

    def validate(self) -> dict:
        """Numerical validation of the estimated transformation.

        * corner reprojection error: H(image corners) vs board corners
        * round-trip error: board -> image -> board on a 10x10 grid
        * check-point error: for extra points the user marked on the board
          (independent of the estimation, so a real accuracy measure)
        * condition number of H (numerical stability)
        """
        rect = self.board_rect()
        proj = apply_homography(self.H, self.image_corners)
        corner_err = float(np.sqrt(((proj - rect) ** 2).sum(axis=1)).max())
        w, h = self.board_px
        gx, gy = np.meshgrid(np.linspace(0, w, 10), np.linspace(0, h, 10))
        grid = np.c_[gx.ravel(), gy.ravel()]
        back = apply_homography(self.H, apply_homography(self.H_inv, grid))
        rt_err = float(np.sqrt(((back - grid) ** 2).sum(axis=1)).max())
        m = {
            "corner_error_px": corner_err,
            "roundtrip_error_px": rt_err,
            "condition": float(np.linalg.cond(self.H)),
        }
        if self.check_points:
            img = np.array([c[0] for c in self.check_points], float)
            brd = np.array([c[1] for c in self.check_points], float)
            e = np.sqrt(((apply_homography(self.H, img) - brd) ** 2).sum(axis=1))
            m["check_error_px"] = float(e.max())
            m["check_error_cm"] = float(e.max() * self.board_cm[0] / w)
        m["ok"] = corner_err < 1.0 and rt_err < 1.0 and m.get("check_error_px", 0) < 0.05 * w
        return m

    def reset(self):
        self.image_corners = None
        self.H = self.H_inv = None
        self.check_points = []
        self.metrics = {}
        self.saved_at = None

    def is_whole_picture(self, tol=2.0) -> bool:
        """True for the "whole camera picture = screen" test calibration (no projector)."""
        if self.image_corners is None:
            return False
        w, h = self.image_size
        full = np.array([(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)], float)
        return bool(np.abs(self.image_corners - full).max() <= tol)

    def rescaled(self, size) -> "Calibration":
        """The same calibration for a camera picture of another size (e.g. IP camera main stream
        2688x1520 -> sub-stream 704x576: same view, fewer pixels). Corners scale with the picture."""
        sx, sy = size[0] / self.image_size[0], size[1] / self.image_size[1]
        c = Calibration(board_px=self.board_px, board_cm=self.board_cm, image_size=(int(size[0]), int(size[1])))
        cps = [((a[0] * sx, a[1] * sy), b) for a, b in self.check_points]
        c.compute(self.image_corners * np.array([sx, sy]), check_points=cps)
        c.saved_at = self.saved_at
        return c

    # -- mapping -----------------------------------------------------------
    def image_to_board(self, pt) -> tuple[float, float] | None:
        if self.H is None or pt is None:
            return None
        q = apply_homography(self.H, pt)[0]
        return float(q[0]), float(q[1])

    def board_to_image(self, pts) -> np.ndarray | None:
        if self.H_inv is None:
            return None
        return apply_homography(self.H_inv, pts)

    def board_to_cm(self, pt) -> tuple[float, float]:
        return (pt[0] * self.board_cm[0] / self.board_px[0],
                pt[1] * self.board_cm[1] / self.board_px[1])

    # -- persistence -------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "image_corners": None if self.image_corners is None else self.image_corners.tolist(),
            "board_px": list(self.board_px),
            "board_cm": list(self.board_cm),
            "image_size": list(self.image_size),
            "H": None if self.H is None else self.H.tolist(),
            "check_points": [[list(map(float, a)), list(map(float, b))] for a, b in self.check_points],
            "metrics": self.metrics,
            "saved_at": self.saved_at,
        }

    def save(self, path: str):
        self.saved_at = time.time()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load(cls, path: str) -> "Calibration":
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        c = cls(board_px=tuple(d.get("board_px", (1920, 1080))),
                board_cm=tuple(d.get("board_cm", (200.0, 120.0))),
                image_size=tuple(d.get("image_size", (640, 480))))
        if d.get("image_corners"):
            cps = [(tuple(a), tuple(b)) for a, b in d.get("check_points", [])]
            c.compute(d["image_corners"], check_points=cps)
        c.saved_at = d.get("saved_at")
        return c
