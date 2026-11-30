"""Automatic projector-camera calibration.

Manual calibration asks the teacher to click the four board corners on the
camera image.  That is slow, depends on where the mouse lands (+-5 px on a
1280x720 frame) and uses *exactly* four points, so there is no way to tell
whether the result is any good.

This module calibrates the system automatically with the projector itself:

    1. the interface shows a black screen -> baseline camera image;
    2. it shows one bright dot at a known screen position, N times
       (a 3 x 3 grid by default);
    3. the camera image of each dot is subtracted from the baseline and the
       dot centroid is measured (sub-pixel, intensity weighted);
    4. a homography camera -> screen is fitted to the 9 correspondences by
       least squares (SVD, see ``utils.geometry.compute_homography_lstsq``);
    5. the *reprojection error* (RMS, in screen pixels) tells the teacher how
       good the calibration is.  A bad dot (reflection, hand in front of the
       camera) is detected as an outlier and dropped.

Because the dots are drawn by the same Pygame window that later displays the
interface, the resulting transform maps camera pixels directly to *interface*
pixels -- the quantity the application really needs -- and the projector's
keystone / offset are absorbed automatically.

Everything here is independent of Pygame so that it can be unit-tested with
synthetic frames.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from detection.components import analyse_components
from utils.geometry import (compute_homography_lstsq, reprojection_errors,
                            rms_error, transform_points)
from utils.image_processing import bgr_to_gray, morphological_open

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def target_grid(width: int, height: int, cols: int = 3, rows: int = 3,
                margin: float = 0.12) -> list[tuple[float, float]]:
    """Screen positions of the calibration dots (row-major order).

    The dots span the central ``1 - 2*margin`` of the screen: close enough
    to the edges for an accurate transform, far enough that the projector's
    edge falloff and the status bar do not hide them.
    """
    xs = np.linspace(margin * width, (1.0 - margin) * width, cols)
    ys = np.linspace(margin * height, (1.0 - margin) * height, rows)
    return [(float(x), float(y)) for y in ys for x in xs]


def mean_gray(frames: list[np.ndarray]) -> np.ndarray:
    """Average of the grayscale versions of several BGR frames (float32).
    Averaging N frames divides the sensor noise by sqrt(N)."""
    acc = None
    for f in frames:
        g = bgr_to_gray(f).astype(np.float32)
        acc = g if acc is None else acc + g
    return acc / float(len(frames))


def find_dot(gray: np.ndarray, baseline: np.ndarray,
             min_peak: float = 40.0,
             min_area: int = 12) -> Optional[tuple[float, float]]:
    """Locate the projected dot in a grayscale image.

    ``gray`` and ``baseline`` are float arrays of equal shape.  The dot is
    whatever became *brighter* since the baseline, which makes the method
    independent of room lighting, wall colour and the camera's gain.

    Steps: positive difference -> threshold at half the peak -> opening
    (despeckle) -> largest connected blob -> intensity-weighted centroid of
    the blob's neighbourhood (sub-pixel accuracy).  Returns ``(x, y)`` in
    camera pixels or ``None`` if no convincing dot is present.
    """
    diff = np.clip(gray - baseline, 0.0, 255.0)
    peak = float(diff.max())
    if peak < min_peak:
        return None                              # nothing lit up
    mask = diff >= 0.5 * peak
    mask = morphological_open(mask, kernel_size=3)
    blobs = analyse_components(mask, min_area=min_area)
    if not blobs:
        return None
    x0, y0, x1, y1 = blobs[0]["bbox"]            # largest blob
    pad = 4
    ya, yb = max(0, y0 - pad), min(diff.shape[0], y1 + pad + 1)
    xa, xb = max(0, x0 - pad), min(diff.shape[1], x1 + pad + 1)
    patch = diff[ya:yb, xa:xb]
    patch = np.where(patch >= 0.25 * peak, patch, 0.0)   # drop the halo
    total = float(patch.sum())
    if total <= 0:
        return None
    yy, xx = np.mgrid[ya:yb, xa:xb]
    return (float((patch * xx).sum() / total),
            float((patch * yy).sum() / total))


@dataclass
class CalibrationResult:
    ok: bool
    message: str = ""
    H: Optional[np.ndarray] = None
    rms: float = 0.0               # screen px
    max_error: float = 0.0         # screen px
    cam_points: list = field(default_factory=list)      # detected (x, y)
    screen_points: list = field(default_factory=list)   # known (x, y)
    errors: list = field(default_factory=list)          # per point, px
    dropped: int = 0               # outliers removed

    @property
    def quality(self) -> str:
        if not self.ok:
            return "failed"
        if self.rms < 3.0:
            return "excellent"
        if self.rms < 7.0:
            return "good"
        return "poor"


def solve_calibration(cam_pts: list, screen_pts: list,
                      max_drop: int = 2) -> CalibrationResult:
    """Fit camera -> screen from (possibly incomplete) correspondences.

    ``cam_pts[i]`` is ``None`` when dot *i* was not found.  After the
    least-squares fit the worst point is dropped (up to ``max_drop`` times)
    while the RMS error is above 6 px *and* more than 5 points remain --
    a simple, explainable outlier rejection.
    """
    idx = [i for i, p in enumerate(cam_pts) if p is not None]
    if len(idx) < 4:
        return CalibrationResult(False,
                                 f"only {len(idx)} of {len(cam_pts)} dots "
                                 "were seen (need at least 4)")
    src = np.array([cam_pts[i] for i in idx], dtype=np.float64)
    dst = np.array([screen_pts[i] for i in idx], dtype=np.float64)
    dropped = 0
    while True:
        try:
            H = compute_homography_lstsq(src, dst)
            err = reprojection_errors(H, src, dst)
        except (ValueError, np.linalg.LinAlgError) as exc:
            return CalibrationResult(False, f"degenerate geometry: {exc}")
        if rms_error(err) > 6.0 and len(src) > 5 and dropped < max_drop:
            worst = int(np.argmax(err))
            src, dst = np.delete(src, worst, 0), np.delete(dst, worst, 0)
            dropped += 1
            continue
        break
    return CalibrationResult(True, "", H, rms_error(err), float(err.max()),
                             [tuple(p) for p in src], [tuple(p) for p in dst],
                             [float(e) for e in err], dropped)


def screen_corners_in_camera(H: np.ndarray, width: int,
                             height: int) -> Optional[list]:
    """Camera positions of the four screen corners (TL, TR, BR, BL), found
    by inverting the camera -> screen homography.  Used to draw the board
    outline on the camera preview and to fill the calibration file."""
    try:
        Hinv = np.linalg.inv(H)
        corners = np.array([[0, 0], [width, 0], [width, height], [0, height]],
                           dtype=np.float64)
        return [tuple(p) for p in transform_points(Hinv, corners)]
    except (np.linalg.LinAlgError, ValueError):
        return None


# ---------------------------------------------------------------------------
# State machine (driven once per UI tick)
# ---------------------------------------------------------------------------

class AutoCalibrator:
    """Sequencer for the dot projection.

    The UI calls :meth:`update` every tick with the newest camera frame.  The
    sequencer waits ``settle`` seconds after changing the picture (projector
    and camera pipelines have latency), then averages ``n_avg`` *new* frames.

    ``current_dot`` is what the UI must draw: ``None`` = all black, or the
    ``(x, y)`` screen position of the dot to show.
    """

    IDLE, BASELINE, DOTS, DONE = "idle", "baseline", "dots", "done"

    def __init__(self, width: int, height: int, cols: int = 3, rows: int = 3,
                 margin: float = 0.12, settle: float = 0.9, n_avg: int = 4):
        self.width, self.height = int(width), int(height)
        self.targets = target_grid(self.width, self.height, cols, rows, margin)
        self.settle = float(settle)
        self.n_avg = int(n_avg)
        self.reset()

    def reset(self) -> None:
        self.state = self.IDLE
        self.index = 0
        self.cam_points: list = []
        self.result: Optional[CalibrationResult] = None
        self._baseline: Optional[np.ndarray] = None
        self._frames: list = []
        self._last_id = -1
        self._t0 = 0.0

    # -- control -----------------------------------------------------------

    def start(self, now: float) -> None:
        self.reset()
        self.state, self._t0 = self.BASELINE, now

    def abort(self) -> None:
        self.reset()

    @property
    def running(self) -> bool:
        return self.state in (self.BASELINE, self.DOTS)

    @property
    def current_dot(self) -> Optional[tuple[float, float]]:
        if self.state == self.DOTS and self.index < len(self.targets):
            return self.targets[self.index]
        return None

    @property
    def progress(self) -> tuple[int, int]:
        return min(self.index, len(self.targets)), len(self.targets)

    # -- per tick ----------------------------------------------------------

    def update(self, frame: Optional[np.ndarray], frame_id: int,
               now: float) -> None:
        """Advance the sequence with the latest camera frame."""
        if not self.running or frame is None:
            return
        if now - self._t0 < self.settle:
            self._frames.clear()                 # still settling
            self._last_id = frame_id
            return
        if frame_id == self._last_id:
            return                               # not a new camera frame
        self._last_id = frame_id
        self._frames.append(frame)
        if len(self._frames) < self.n_avg:
            return
        gray = mean_gray(self._frames)
        self._frames = []

        if self.state == self.BASELINE:
            self._baseline = gray
            self.state, self.index, self._t0 = self.DOTS, 0, now
            return

        # DOTS: measure the dot that is currently displayed.
        pt = find_dot(gray, self._baseline)
        self.cam_points.append(pt)
        logger.info("Dot %d/%d at screen %s -> camera %s", self.index + 1,
                    len(self.targets), self.targets[self.index], pt)
        self.index += 1
        self._t0 = now
        if self.index >= len(self.targets):
            self.result = solve_calibration(self.cam_points, self.targets)
            self.state = self.DONE
