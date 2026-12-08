"""Tests of our own implementations: homography (calibration), image operations, remote mapping.
OpenCV is used here only as a REFERENCE to check our NumPy code gives the same answer.

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import image_ops as ops  # noqa: E402
from core.calibration import Calibration, apply_homography, compute_homography, quad_problems  # noqa: E402
from core.remote import QT_KEY_PAGE_DOWN, QT_KEY_PAGE_UP, RemoteAction, RemoteInput  # noqa: E402

CORNERS = [(212, 95), (1080, 120), (1050, 640), (180, 610)]     # board corners seen by the camera


class HomographyTests(unittest.TestCase):
    def test_corners_map_exactly_to_the_board_corners(self):
        board = np.array([(0, 0), (1920, 0), (1920, 1080), (0, 1080)], float)
        H = compute_homography(np.array(CORNERS, float), board)
        out = apply_homography(H, CORNERS)
        self.assertLess(np.abs(out - board).max(), 1e-6)

    def test_same_as_opencv(self):
        board = np.array([(0, 0), (1920, 0), (1920, 1080), (0, 1080)], np.float32)
        ours = compute_homography(np.array(CORNERS, float), board.astype(float))
        ref = cv2.getPerspectiveTransform(np.array(CORNERS, np.float32), board)
        self.assertLess(np.abs(ours / ours[2, 2] - ref / ref[2, 2]).max(), 1e-6)

    def test_calibration_object_and_inverse(self):
        cal = Calibration(image_size=(1280, 720))
        cal.compute(CORNERS, board_px=(1920, 1080))
        self.assertTrue(cal.valid)
        x, y = cal.image_to_board(CORNERS[2])
        self.assertAlmostEqual(x, 1920, delta=1e-6)
        self.assertAlmostEqual(y, 1080, delta=1e-6)
        back = apply_homography(cal.H_inv, [(960, 540)])[0]
        self.assertAlmostEqual(cal.image_to_board(back)[0], 960, delta=1e-6)

    def test_calibration_follows_a_smaller_camera_picture(self):
        """Main stream 2688x1520 -> sub-stream 704x576: the same board point maps to the same place."""
        big = Calibration(image_size=(2688, 1520))
        big.compute([(x * 2.1, y * 2.1) for x, y in CORNERS], board_px=(1920, 1080))
        small = big.rescaled((704, 576))
        self.assertEqual(small.image_size, (704, 576))
        pt = (900 * 2.1, 400 * 2.1)
        sx, sy = 704 / 2688, 576 / 1520
        a, b = big.image_to_board(pt), small.image_to_board((pt[0] * sx, pt[1] * sy))
        self.assertLess(abs(a[0] - b[0]) + abs(a[1] - b[1]), 1e-6)

    def test_bad_corner_order_is_reported(self):
        crossed = np.array([CORNERS[0], CORNERS[2], CORNERS[1], CORNERS[3]], float)
        self.assertTrue(quad_problems(crossed))
        self.assertFalse(quad_problems(np.array(CORNERS, float)))


class ImageOpsTests(unittest.TestCase):
    def test_dilate_erode_like_opencv(self):
        m = np.zeros((40, 40), bool)
        m[10:20, 12:25] = True
        m[30, 30] = True
        k = np.ones((3, 3), np.uint8)
        self.assertTrue(np.array_equal(ops.dilate(m, 1), cv2.dilate(m.astype(np.uint8), k) > 0))
        self.assertTrue(np.array_equal(ops.erode(m, 1), cv2.erode(m.astype(np.uint8), k, borderValue=0) > 0))

    def test_connected_components_like_opencv(self):
        m = np.zeros((50, 50), bool)
        m[5:15, 5:15] = True                    # square, area 100
        m[30:33, 30:40] = True                  # bar, area 30
        m[44, 44] = m[45, 45] = True            # diagonal pair: one 8-connected blob
        comps = ops.connected_components(m)
        n, _, stats, cents = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8)
        self.assertEqual(len(comps), n - 1)
        ours = sorted((c.area, round(c.cx, 3), round(c.cy, 3)) for c in comps)
        ref = sorted((int(stats[i, cv2.CC_STAT_AREA]), round(cents[i][0], 3), round(cents[i][1], 3))
                     for i in range(1, n))
        self.assertEqual(ours, ref)

    def test_polygon_mask(self):
        m = ops.convex_polygon_mask((100, 100), np.array([(10, 10), (90, 10), (90, 90), (10, 90)], float))
        self.assertTrue(m[50, 50])
        self.assertFalse(m[5, 50])


class PointerWithoutCalibrationTests(unittest.TestCase):
    def test_no_hand_pointer_before_calibration_except_drawing_board(self):
        """Not calibrated: no hand pointer on the other screens; on the drawing board the
        whole camera picture is the screen (draw with the hand without calibrating)."""
        from core.detection import DetectionResult
        from core.interaction import InteractionController
        ic = InteractionController(Calibration())                  # not calibrated
        res = DetectionResult(detected=True, status="tracking", point=(320, 120), image_size=(640, 480))
        self.assertFalse(ic.update_pointer(res).visible)            # menu, viewer, ...
        self.assertIsNone(ic.click_for(RemoteAction.NEXT))
        ic.whole_picture_if_uncalibrated = True                     # drawing board
        p = ic.update_pointer(res)
        self.assertTrue(p.visible)
        self.assertAlmostEqual(p.norm_xy[0], 0.5)
        self.assertAlmostEqual(p.norm_xy[1], 0.25)
        self.assertIsNotNone(ic.click_for(RemoteAction.NEXT))     # Next clicks at the hand


class RemoteTests(unittest.TestCase):
    def test_default_codes(self):
        r = RemoteInput()
        self.assertIs(r.handle_key(QT_KEY_PAGE_DOWN, 0, 0), RemoteAction.NEXT)
        self.assertIs(r.handle_key(QT_KEY_PAGE_UP, 0, 0), RemoteAction.PREVIOUS)
        self.assertIsNone(r.handle_key(0x41, 0, 0))            # 'A' is not a remote key
        self.assertEqual(RemoteAction.NEXT.click, "left")
        self.assertEqual(RemoteAction.PREVIOUS.click, "right")

    def test_learn_a_new_code(self):
        r = RemoteInput()
        r.learn(RemoteAction.NEXT, 0x1000099, 300, 176, "Media Next")
        self.assertIs(r.handle_key(0x1000099, 300, 176), RemoteAction.NEXT)


if __name__ == "__main__":
    unittest.main()
