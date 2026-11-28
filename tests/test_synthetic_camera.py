import unittest
import numpy as np
from camera.synthetic_camera import SyntheticCamera, PATTERNS
from config import LaserConfig
from detection.laser_detector import LaserDetector
from core.types import Status


class TestSyntheticCamera(unittest.TestCase):
    def cam(self, **kw):
        return SyntheticCamera(realtime=False, **kw)

    def test_frame_format(self):
        ok, f = self.cam().read()
        self.assertTrue(ok)
        self.assertEqual(f.shape, (480, 640, 3))
        self.assertEqual(f.dtype, np.uint8)

    def test_deterministic_and_restart(self):
        c = self.cam()
        first = c.read()[1]
        c.read()
        c.restart()
        self.assertTrue(np.array_equal(first, c.read()[1]))

    def test_all_patterns_inside_frame(self):
        for p in PATTERNS:
            c = self.cam(pattern=p)
            for _ in range(240):
                c.read()
                if c.truth is not None:
                    self.assertTrue(0 <= c.truth[0] < 640 and 0 <= c.truth[1] < 480, p)

    def test_blink_pattern_hides_dot(self):
        c = self.cam(pattern="blink")
        hidden = 0
        for _ in range(240):
            c.read()
            hidden += c.truth is None
        self.assertGreater(hidden, 0)

    def test_detector_error_small_on_every_pattern(self):
        for p in PATTERNS:
            c, det = self.cam(pattern=p), LaserDetector(LaserConfig())
            worst, n = 0.0, 0
            for i in range(240):
                _, f = c.read()
                s = det.detect(f, i / 30)
                if c.truth is None:
                    self.assertEqual(s.status, Status.LOST, p)
                else:
                    self.assertEqual(s.status, Status.TRACKING, f"{p} frame {i}")
                    worst = max(worst, np.hypot(s.x - c.truth[0], s.y - c.truth[1]))
                    n += 1
            self.assertLess(worst, 1.5, p)


if __name__ == "__main__":
    unittest.main()
