"""Tests for the automatic projector-camera calibration."""

import cv2
import numpy as np

from calibration.auto_calibration import (AutoCalibrator, find_dot,
                                          mean_gray, screen_corners_in_camera,
                                          solve_calibration, target_grid)
from utils.geometry import (compute_homography_lstsq, reprojection_errors,
                            rms_error, transform_points)

W, H = 1280, 720
CAM = (640, 480)
# Ground truth screen -> camera perspective (a tilted, shifted view).
H_S2C = np.array([[0.42, 0.04, 90.0], [0.02, 0.45, 60.0], [1e-5, 2e-5, 1.0]])


def render_camera(dot=None, noise=2.0, seed=0, bad_dot=False):
    """Camera image of the projected screen showing an optional dot."""
    rng = np.random.default_rng(seed)
    frame = np.full((CAM[1], CAM[0], 3), 35, np.uint8)
    if dot is not None:
        cx, cy = transform_points(H_S2C, np.array(dot))
        cv2.circle(frame, (int(round(cx)), int(round(cy))), 7,
                   (255, 255, 255), -1)
    if bad_dot:                                   # stray reflection
        cv2.circle(frame, (30, 30), 6, (255, 255, 255), -1)
    frame = frame.astype(np.float32) + rng.normal(0, noise, frame.shape)
    return np.clip(frame, 0, 255).astype(np.uint8)


def run_calibrator(**kw):
    cal = AutoCalibrator(W, H, settle=0.2, n_avg=3)
    t, fid = 0.0, 0
    cal.start(t)
    while cal.running and t < 200:
        t += 0.05
        fid += 1
        cal.update(render_camera(cal.current_dot, seed=fid, **kw), fid, t)
    return cal


def test_target_grid_layout():
    pts = target_grid(W, H, 3, 3, margin=0.1)
    assert len(pts) == 9
    assert pts[0] == (0.1 * W, 0.1 * H) and pts[-1] == (0.9 * W, 0.9 * H)


def test_find_dot_subpixel():
    base = mean_gray([render_camera(None)])
    img = mean_gray([render_camera((640, 360))])
    expect = transform_points(H_S2C, np.array([640, 360]))
    got = find_dot(img, base)
    assert got is not None
    assert np.hypot(got[0] - expect[0], got[1] - expect[1]) < 1.0


def test_find_dot_none_when_dark():
    base = mean_gray([render_camera(None)])
    assert find_dot(mean_gray([render_camera(None, seed=5)]), base) is None


def test_lstsq_homography_recovers_truth():
    src = np.array(target_grid(W, H))
    cam = transform_points(H_S2C, src)
    Hc = compute_homography_lstsq(cam, src)
    assert rms_error(reprojection_errors(Hc, cam, src)) < 1e-6


def test_solver_drops_outlier():
    src = target_grid(W, H)
    cam = [tuple(p) for p in transform_points(H_S2C, np.array(src))]
    cam[4] = (cam[4][0] + 60, cam[4][1] - 45)         # one bad measurement
    res = solve_calibration(cam, src)
    assert res.ok and res.dropped >= 1 and res.rms < 3.0


def test_solver_needs_four_points():
    src = target_grid(W, H)
    cam = [None] * 9
    cam[0] = (10, 10)
    assert not solve_calibration(cam, src).ok


def test_full_sequence_accuracy():
    cal = run_calibrator()
    res = cal.result
    assert res is not None and res.ok
    assert res.rms < 2.0 and res.quality in ("excellent", "good")
    # The recovered mapping must send camera points to the right screen px.
    probe = transform_points(H_S2C, np.array([[200.0, 100.0], [1000.0, 600.0]]))
    back = transform_points(res.H, probe)
    assert np.allclose(back, [[200, 100], [1000, 600]], atol=3.0)


def test_sequence_survives_stray_reflection():
    cal = run_calibrator(bad_dot=True)
    assert cal.result is not None and cal.result.ok
    assert cal.result.rms < 3.0


def test_corners_in_camera_roundtrip():
    corners = screen_corners_in_camera(H_S2C_inv(), W, H)
    expect = transform_points(H_S2C, np.array([[0, 0], [W, 0], [W, H], [0, H]]))
    assert np.allclose(corners, expect, atol=1e-6)


def H_S2C_inv():
    return np.linalg.inv(H_S2C)
