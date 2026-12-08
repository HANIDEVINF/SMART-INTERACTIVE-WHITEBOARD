"""Pointer detection tests (no camera, no MediaPipe needed: the hand model is replaced by a fake).

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.detection import (INDEX_TIP, DetectionParams, OneEuroFilter,  # noqa: E402
                            PointerDetector, PointerTracker)

W, H = 1280, 720
BOARD = [(140, 80), (1140, 90), (1150, 650), (130, 640)]      # board corners in the camera picture


# ----------------------------------------------------------------------------- hand
def hand_at(x, y, score=0.9):
    """21 normalised landmarks, index tip at pixel (x, y), the rest of the hand below it."""
    pts = np.zeros((21, 2), np.float32)
    pts[:, 0] = x / W
    pts[:, 1] = (y + 90) / H
    pts[INDEX_TIP] = (x / W, y / H)
    return pts, score


class FakeModel:
    """Stand-in for MediaPipe: returns the scripted hands, frame after frame."""

    def __init__(self, script):
        self.script = list(script)

    def detect_for_video(self, rgb, ts):
        assert rgb.shape[1] <= 700                     # the frame was decimated
        return self.script.pop(0) if self.script else []

    def close(self):
        pass


FRAME = np.zeros((H, W, 3), np.uint8)


def hand(script):
    pd = PointerDetector(DetectionParams(), landmarker=FakeModel(script))
    pd.set_board_polygon(BOARD)
    return pd


class HandTests(unittest.TestCase):
    def test_index_tip_is_the_pointer(self):
        res = [hand([[hand_at(600, 300)]] * 5).process(FRAME) for _ in range(5)][-1]
        self.assertEqual(res.status, "tracking")
        self.assertAlmostEqual(res.point[0], 600, delta=1)

    def test_hand_outside_board_ignored_and_board_hand_chosen(self):
        pd = hand([[hand_at(1220, 40, 0.99), hand_at(500, 400, 0.6)]] * 3)
        res = [pd.process(FRAME) for _ in range(3)][-1]
        self.assertAlmostEqual(res.point[0], 500, delta=1)

    def test_one_frame_jump_refused_then_confirmed_jump_accepted(self):
        pd = hand([[hand_at(400, 300)]] * 5 + [[hand_at(1000, 600)]] + [[hand_at(402, 301)]] * 2)
        out = [pd.process(FRAME) for _ in range(8)]
        self.assertEqual(out[5].status, "lost")
        self.assertLess(abs(out[5].point[0] - 400), 3)
        pd = hand([[hand_at(400, 300)]] * 5 + [[hand_at(1000, 600)]] * 3)
        out = [pd.process(FRAME) for _ in range(8)]
        self.assertEqual(out[7].status, "tracking")
        self.assertAlmostEqual(out[7].point[0], 1000, delta=1)

    def test_hold_then_none(self):
        pd = hand([[hand_at(400, 300)]] * 3)
        out = [pd.process(FRAME) for _ in range(3 + 8 + 1)]
        self.assertTrue(all(r.status == "lost" for r in out[3:11]))
        self.assertEqual(out[-1].status, "none")
        self.assertIsNone(out[-1].point)

    def test_missing_model_is_reported(self):
        import core.detection as d
        old = d.MODEL_PATH
        d.MODEL_PATH = "/nonexistent/model.task"
        try:
            pd = PointerDetector(DetectionParams())
            self.assertIn("unavailable", pd.note)
            self.assertFalse(pd.process(FRAME).detected)
        finally:
            d.MODEL_PATH = old


class FilterAndParamsTests(unittest.TestCase):
    def test_one_euro_smooths_jitter(self):
        f, rng = OneEuroFilter(1.2, 0.05), np.random.default_rng(1)
        raw = 300 + rng.normal(0, 3, 200)
        out = [f(v, i / 30) for i, v in enumerate(raw)]
        self.assertLess(np.std(out[50:]), np.std(raw[50:]) / 2)

    def test_tracker_hold(self):
        t = PointerTracker(1.0, 0.05, hold_frames=2)
        t.update((10, 10), 0.0)
        self.assertEqual(t.update(None, 0.03)[1], "lost")
        self.assertEqual(t.update(None, 0.06)[1], "lost")
        self.assertEqual(t.update(None, 0.09)[1], "none")

    def test_old_settings_are_ignored(self):
        """Settings saved by older versions (laser method, sensitivity) still load."""
        p = DetectionParams.from_dict({"method": "laser", "laser_sensitivity": "high", "restrict_to_board": False})
        self.assertFalse(p.restrict_to_board)
        self.assertFalse(hasattr(p, "laser_sensitivity"))


if __name__ == "__main__":
    unittest.main()
