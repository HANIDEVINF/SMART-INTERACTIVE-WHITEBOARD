import unittest
import cv2
import numpy as np
from config import LaserConfig
from core.types import Status
from detection.laser_detector import LaserDetector
from utils.drawing_utils import draw_disc
from utils.image_processing import bgr_to_hsv, erode, dilate, find_blobs


def board(w=640, h=480):
    return np.full((h, w, 3), 200, dtype=np.uint8)


def with_dot(x, y, w=640, h=480):
    f = board(w, h)
    draw_disc(f, x, y, 6, (30, 30, 255))
    draw_disc(f, x, y, 2, (220, 220, 255))
    return f


class TestOwnVsOpenCV(unittest.TestCase):
    def test_hsv_matches_opencv(self):
        rng = np.random.default_rng(1)
        img = rng.integers(0, 256, (80, 80, 3), dtype=np.uint8)
        ours = bgr_to_hsv(img).astype(int)
        ref = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(int)
        dh = np.abs(ours[..., 0] - ref[..., 0])
        dh = np.minimum(dh, 180 - dh)                   # hue is circular
        self.assertLessEqual(dh.max(), 1)
        self.assertLessEqual(np.abs(ours[..., 1:] - ref[..., 1:]).max(), 1)

    def test_morphology_matches_opencv_interior(self):
        rng = np.random.default_rng(2)
        m = rng.random((60, 60)) > 0.4
        k = np.ones((3, 3), np.uint8)
        inner = (slice(1, -1), slice(1, -1))            # borders are handled differently by OpenCV
        self.assertTrue(np.array_equal(erode(m, 3)[inner], cv2.erode(m.astype(np.uint8), k).astype(bool)[inner]))
        self.assertTrue(np.array_equal(dilate(m, 3)[inner], cv2.dilate(m.astype(np.uint8), k).astype(bool)[inner]))

    def test_centroid_matches_cv2_moments(self):
        m = np.zeros((50, 50), bool)
        m[10:20, 30:38] = True
        blob = find_blobs(m)[0]
        mo = cv2.moments(m.astype(np.uint8), binaryImage=True)
        self.assertAlmostEqual(blob.cx, mo["m10"] / mo["m00"])
        self.assertAlmostEqual(blob.cy, mo["m01"] / mo["m00"])
        self.assertEqual(blob.area, 80)


class TestLaserDetector(unittest.TestCase):
    def setUp(self):
        self.det = LaserDetector(LaserConfig())

    def test_detects_static_dot(self):
        s = self.det.detect(with_dot(320, 240), 0.0)
        self.assertEqual(s.status, Status.TRACKING)
        self.assertAlmostEqual(s.x, 320, delta=1.0)
        self.assertAlmostEqual(s.y, 240, delta=1.0)

    def test_follows_moving_dot(self):
        for i in range(20):
            x, y = 100 + 20 * i, 80 + 15 * i
            s = self.det.detect(with_dot(x, y), i / 30)
            self.assertEqual(s.status, Status.TRACKING)
            self.assertAlmostEqual(s.x, x, delta=1.0)
            self.assertAlmostEqual(s.y, y, delta=1.0)

    def test_dot_disappears(self):
        self.assertEqual(self.det.detect(with_dot(200, 200), 0).status, Status.TRACKING)
        self.assertEqual(self.det.detect(board(), 0.1).status, Status.LOST)

    def test_dot_near_image_border(self):
        s = self.det.detect(with_dot(3, 3), 0)         # partly outside the frame
        self.assertIn(s.status, (Status.TRACKING, Status.LOST))   # must not crash

    def test_rejects_isolated_noise_pixels(self):
        f = board()
        rng = np.random.default_rng(0)
        for _ in range(60):
            f[rng.integers(0, 480), rng.integers(0, 640)] = (30, 30, 255)
        self.assertEqual(self.det.detect(f, 0).status, Status.LOST)

    def test_rejects_large_red_object(self):
        f = board()
        f[100:140, 100:140] = (30, 30, 255)             # 40x40 = 1600 px > max_area
        self.assertEqual(self.det.detect(f, 0).status, Status.LOST)

    def test_rejects_elongated_red_line(self):
        f = board()
        f[200:203, 100:160] = (30, 30, 255)             # 60x3 line: area ok, aspect ratio not
        self.assertEqual(self.det.detect(f, 0).status, Status.LOST)

    def test_dot_plus_noise_still_found(self):
        f = with_dot(400, 300)
        f[10, 10] = (30, 30, 255)
        s = self.det.detect(f, 0)
        self.assertAlmostEqual(s.x, 400, delta=1.0)

    def test_dark_and_pale_red_ignored(self):
        f = board()
        f[50:60, 50:60] = (40, 40, 130)                 # too dark
        f[80:90, 80:90] = (190, 190, 255)               # too pale
        self.assertEqual(self.det.detect(f, 0).status, Status.LOST)


if __name__ == "__main__":
    unittest.main()
