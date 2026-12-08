"""Hand gestures (core/gestures.py) on synthetic hands: fingers up / down, zoom, next / previous."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.gestures import NEXT, PREVIOUS, HandActions, read_hand  # noqa: E402

BASES = {1: (-45, -95), 2: (-15, -105), 3: (15, -100), 4: (42, -88)}   # MCP of index..pinky


def make_hand(fingers, thumb_gap=1.0, x=300, y=400):
    """21 points (pixels) of a hand, palm facing the camera. fingers = (thumb, index, middle,
    ring, pinky) True = up. thumb_gap scales the thumb-index opening (zoom pinch)."""
    p = np.zeros((21, 3), np.float32)
    p[0, :2] = (0, 0)                                           # wrist
    for f in range(1, 5):
        mcp = np.array(BASES[f], np.float32)
        i = 1 + 4 * f                                           # 5, 9, 13, 17
        p[i, :2] = mcp
        p[i + 1, :2] = mcp + (0, -40)                           # PIP
        if fingers[f]:
            p[i + 2, :2] = mcp + (0, -70)
            p[i + 3, :2] = mcp + (0, -95)
        else:                                                   # curled back to the palm
            p[i + 2, :2] = mcp + (0, -15)
            p[i + 3, :2] = mcp + (0, 10)
    p[1, :2] = (40, -30)
    p[2, :2] = (70, -55)
    if fingers[0]:
        d = np.array([25, -20], np.float32) * thumb_gap
        p[3, :2] = p[2, :2] + d
        p[4, :2] = p[2, :2] + 2 * d
    else:
        p[3, :2] = (40, -70)
        p[4, :2] = (-10, -80)
    p[:, 0] += x
    p[:, 1] += y
    return p


def run(actions, frames, t0=0.0, dt=1 / 30):
    out = []
    for k, f in enumerate(frames):
        out.append(actions.update(f, t0 + k * dt))
    return out


class FingerTests(unittest.TestCase):
    def test_fingers_are_read(self):
        for pattern in [(True,) * 5, (False,) * 5, (False, True, False, False, False),
                        (False, True, True, False, False), (False, True, True, True, False),
                        (True, True, False, False, False)]:
            fingers, _ = read_hand(make_hand(pattern))
            self.assertEqual(fingers, pattern)

    def test_size_does_not_matter(self):
        small = make_hand((False, True, True, False, False))
        big = (small - small[0]) * 3 + small[0]
        self.assertEqual(read_hand(small)[0], read_hand(big)[0])


class ActionTests(unittest.TestCase):
    def test_two_fingers_next_once(self):
        a = HandActions()
        out = run(a, [make_hand((False, True, True, False, False))] * 60)       # 2 s held
        navs = [o.nav for o in out if o.nav]
        self.assertEqual(navs, [NEXT])                                           # once, not repeated
        self.assertTrue(any(0 < o.nav_progress < 1 for o in out))                # progress shown

    def test_three_fingers_previous(self):
        out = run(HandActions(), [make_hand((True, True, True, True, False))] * 40)
        self.assertIn(PREVIOUS, [o.nav for o in out])

    def test_index_alone_writes(self):
        out = run(HandActions(), [make_hand((False, True, False, False, False))] * 60)
        self.assertTrue(out[-1].draw)                                            # pen down
        self.assertFalse(any(o.nav or o.zoom or o.busy for o in out))           # nothing else

    def test_pen_lifts_when_the_hand_opens(self):
        frames = [make_hand((False, True, False, False, False))] * 30 + [make_hand((True,) * 5)] * 30
        out = run(HandActions(), frames)
        self.assertTrue(out[29].draw)
        self.assertFalse(out[-1].draw)

    def test_thumb_out_moves_without_writing(self):
        out = run(HandActions(), [make_hand((True, True, False, False, False))] * 10)
        self.assertFalse(any(o.draw for o in out))

    def test_short_gesture_does_not_change_page(self):
        frames = [make_hand((False, True, True, False, False))] * 10 + [make_hand((False, True, False, False, False))] * 30
        self.assertFalse(any(o.nav for o in run(HandActions(), frames)))

    def test_pinch_zoom(self):
        frames = [make_hand((True, True, False, False, False), 1.0)] * 20 \
            + [make_hand((True, True, False, False, False), g) for g in np.linspace(1.0, 1.8, 20)] \
            + [make_hand((True, True, False, False, False), 1.8)] * 10
        out = run(HandActions(), frames)
        self.assertEqual(sum(o.zoom_start for o in out), 1)
        self.assertTrue(out[-1].zoom)
        d = lambda h: np.linalg.norm(h[4, :2] - h[8, :2])
        expected = d(frames[-1]) / d(frames[0])                                  # thumb-index gap ratio
        self.assertGreater(out[-1].scale, 1.05)                                  # fingers apart = zoom in
        self.assertAlmostEqual(out[-1].scale, expected, delta=0.03)
        self.assertTrue(out[-1].busy)
        self.assertFalse(any(o.nav for o in out))

    def test_lost_hand_ends_zoom(self):
        frames = [make_hand((True, True, False, False, False))] * 20 + [None] * 30
        out = run(HandActions(), frames)
        self.assertTrue(out[19].zoom)
        self.assertFalse(out[-1].zoom)


if __name__ == "__main__":
    unittest.main()
