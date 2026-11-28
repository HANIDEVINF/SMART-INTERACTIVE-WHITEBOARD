import unittest
import numpy as np
from config import SmootherConfig
from core.types import PointerState, Status
from detection.pointer_smoother import PointerSmoother


def raw(x, y, t):
    return PointerState(x, y, 1.0, Status.TRACKING, t)


def nothing(t):
    return PointerState(None, None, 0.0, Status.LOST, t)


class TestSmoother(unittest.TestCase):
    def test_first_sample_unchanged(self):
        s = PointerSmoother(SmootherConfig(alpha=0.3)).update(raw(100, 50, 0))
        self.assertEqual((s.x, s.y), (100, 50))

    def test_reduces_jitter(self):
        rng = np.random.default_rng(0)
        sm = PointerSmoother(SmootherConfig(alpha=0.3))
        xs = rng.normal(300, 3, 300)
        out = [sm.update(raw(x, 200, i / 30)).x for i, x in enumerate(xs)]
        self.assertLess(np.std(out[50:]), np.std(xs[50:]) * 0.6)

    def test_hold_then_lost(self):
        sm = PointerSmoother(SmootherConfig(alpha=1.0, hold_seconds=0.5))
        sm.update(raw(10, 20, 0.0))
        h = sm.update(nothing(0.3))
        self.assertEqual((h.status, h.x, h.y), (Status.HELD, 10, 20))
        l = sm.update(nothing(0.8))
        self.assertEqual(l.status, Status.LOST)
        self.assertIsNone(l.x)

    def test_no_glide_after_reappearing(self):
        sm = PointerSmoother(SmootherConfig(alpha=0.2, hold_seconds=0.1))
        sm.update(raw(0, 0, 0.0))
        sm.update(nothing(1.0))                      # lost -> history cleared
        s = sm.update(raw(500, 400, 1.1))
        self.assertEqual((s.x, s.y), (500, 400))


if __name__ == "__main__":
    unittest.main()
