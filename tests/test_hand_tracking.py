"""Unit tests of the hand-tracking module.

Run from the smart_board folder:
    python -m unittest discover -s tests -v

* Classifier / filters / tracker tests use synthetic skeletons: no camera,
  no MediaPipe needed.
* ``ImageTests`` run the full pipeline (MediaPipe) on sample photos placed in
  tests/data (download them with  python tools/hand_samples.py). They are
  skipped when MediaPipe or the photos are missing.
"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from core.hand_tracking.config import GestureConfig, HandTrackingConfig, TrackingConfig  # noqa: E402
from core.hand_tracking.filters import GestureStabilizer, OneEuroFilter2D  # noqa: E402
from core.hand_tracking.gestures import classify, finger_states  # noqa: E402
from core.hand_tracking.landmarks import HandObservation  # noqa: E402
from core.hand_tracking.tracker import FrameAnalysis, HandTrackerCore  # noqa: E402
from core.hand_tracking.types import FrameResult, Gesture  # noqa: E402
from core.hand_tracking.validation import anatomy_score  # noqa: E402
from synthetic_hand import GESTURE_POSES, hand_pose, random_rotation, to_image  # noqa: E402

EXPECTED = {
    "OPEN": (Gesture.OPEN, 5), "CLOSED": (Gesture.CLOSED, 0),
    "POINTING": (Gesture.POINTING, 1), "POINTING_THUMB_OUT": (Gesture.POINTING, 2),
    "PARTIAL_V": (Gesture.PARTIAL, 2), "PARTIAL_THUMB": (Gesture.PARTIAL, 1),
    "PARTIAL_3": (Gesture.PARTIAL, 3), "PARTIAL_PINKY": (Gesture.PARTIAL, 1),
}


def make_obs(world, center=(0.5, 0.5), scale=2.5, size=(1280, 720), score=0.95):
    return HandObservation(to_image(world, center, scale), world, "Right", score, size)


class GestureTests(unittest.TestCase):
    cfg = GestureConfig()

    def _classify(self, world, **kw):
        obs = make_obs(world, **kw)
        states = finger_states(obs, self.cfg)
        return classify(states, obs.hand_size_px, obs.handedness_score, self.cfg), states

    def test_canonical_poses(self):
        for name, (fingers, thumb) in GESTURE_POSES.items():
            (g, conf, count), _ = self._classify(hand_pose(fingers, thumb))
            self.assertEqual((g, count), EXPECTED[name], name)
            self.assertGreater(conf, 0.5, name)

    def test_rotation_invariance(self):
        """Same pose, 50 random 3-D orientations: same gesture (world landmarks)."""
        rng = np.random.default_rng(0)
        for name, (fingers, thumb) in GESTURE_POSES.items():
            base = hand_pose(fingers, thumb)
            for _ in range(50):
                world = base @ random_rotation(rng).T
                (g, _, count), _ = self._classify(world)
                self.assertEqual((g, count), EXPECTED[name], name)

    def test_scale_invariance(self):
        for s in (0.6, 1.0, 1.5):          # child to large adult hand
            for name, (fingers, thumb) in GESTURE_POSES.items():
                (g, _, count), _ = self._classify(hand_pose(fingers, thumb) * s)
                self.assertEqual((g, count), EXPECTED[name], f"{name} x{s}")

    def test_noise_robustness(self):
        """Landmark noise of 3 mm (typical model jitter): >= 95 % correct."""
        rng = np.random.default_rng(1)
        ok = total = 0
        for name, (fingers, thumb) in GESTURE_POSES.items():
            base = hand_pose(fingers, thumb)
            for _ in range(40):
                (g, _, _), _ = self._classify(base + rng.normal(0, 0.003, base.shape))
                ok += g in (EXPECTED[name][0], Gesture.UNKNOWN)
                total += 1
        self.assertGreaterEqual(ok / total, 0.95)

    def test_too_small_hand_is_unknown(self):
        # far away: palm only a few pixels long -> no gesture claimed
        (g, conf, count), _ = self._classify(hand_pose(*GESTURE_POSES["OPEN"]), scale=0.15)
        self.assertEqual(g, Gesture.UNKNOWN)
        self.assertIsNone(count)

    def test_finger_out_of_frame(self):
        # index tip outside the image -> undecided -> cannot claim OPEN
        world = hand_pose(*GESTURE_POSES["OPEN"])
        obs = make_obs(world, center=(0.5, 0.05))
        states = finger_states(obs, self.cfg)
        self.assertIn(None, [s.extended for s in states])
        g, _, _ = classify(states, obs.hand_size_px, 0.95, self.cfg)
        self.assertEqual(g, Gesture.UNKNOWN)

    def test_pointing_independent_of_uncertain_thumb(self):
        world = hand_pose(*GESTURE_POSES["POINTING"])
        obs = make_obs(world)
        states = finger_states(obs, self.cfg)
        states[0].extended = None                    # thumb undecided
        g, _, count = classify(states, obs.hand_size_px, 0.95, self.cfg)
        self.assertEqual(g, Gesture.POINTING)
        self.assertIsNone(count)


class AnatomyTests(unittest.TestCase):
    def test_real_proportions_accepted(self):
        for fingers, thumb in GESTURE_POSES.values():
            self.assertTrue(anatomy_score(hand_pose(fingers, thumb))[0])

    def test_impossible_skeleton_rejected(self):
        pts = hand_pose(*GESTURE_POSES["OPEN"])
        pts[6:9] = pts[5] + (pts[6:9] - pts[5]) * 4     # index 4x too long
        self.assertFalse(anatomy_score(pts)[0])
        self.assertFalse(anatomy_score(np.zeros((21, 3)))[0])


class FilterTests(unittest.TestCase):
    def test_one_euro_reduces_jitter(self):
        rng = np.random.default_rng(2)
        f = OneEuroFilter2D(1.0, 0.015)
        raw, out = [], []
        for i in range(300):
            p = np.array([400.0, 300.0]) + rng.normal(0, 3, 2)
            raw.append(p)
            out.append(f(p, i / 30))
        self.assertLess(np.std(np.array(out[30:]), axis=0).mean(), 0.5 * np.std(np.array(raw[30:]), axis=0).mean())

    def test_one_euro_follows_fast_motion(self):
        f = OneEuroFilter2D(1.0, 0.015)
        x = None
        for i in range(30):                     # 1500 px/s motion
            x = f((50.0 * i, 0.0), i / 30)
        self.assertLess(abs(x[0] - 50.0 * 29), 60)   # lag below ~1.2 frame

    def test_stabilizer_rejects_single_wrong_frame(self):
        s = GestureStabilizer(GestureConfig())
        seq = [Gesture.OPEN] * 6 + [Gesture.CLOSED] + [Gesture.OPEN] * 3
        out = [s.update(g, 0.9, 5, i / 30)[0] for i, g in enumerate(seq)]
        self.assertTrue(all(g == Gesture.OPEN for g in out[2:]))

    def test_stabilizer_follows_real_change_quickly(self):
        s = GestureStabilizer(GestureConfig())
        for i in range(8):
            s.update(Gesture.OPEN, 0.9, 5, i / 30)
        frames = 0
        while s.gesture != Gesture.CLOSED:
            s.update(Gesture.CLOSED, 0.9, 0, (8 + frames) / 30)
            frames += 1
        self.assertLessEqual(frames, 3)

    def test_stabilizer_holds_then_unknown(self):
        cfg = GestureConfig(hold_ms=300)
        s = GestureStabilizer(cfg)
        for i in range(5):
            s.update(Gesture.POINTING, 0.9, 1, i / 30)
        self.assertEqual(s.update(Gesture.UNKNOWN, 0, None, 0.30)[0], Gesture.POINTING)
        self.assertEqual(s.update(Gesture.UNKNOWN, 0, None, 0.60)[0], Gesture.UNKNOWN)


class TrackerTests(unittest.TestCase):
    def _analysis(self, cx, cy, hand="Right"):
        world = hand_pose(*GESTURE_POSES["OPEN"])
        obs = HandObservation(to_image(world, (cx, cy), 2.5), world, hand, 0.95, (1280, 720))
        return FrameAnalysis(obs, [], Gesture.OPEN, 0.9, 5)

    def test_confirmation_hold_and_removal(self):
        core = HandTrackerCore(TrackingConfig(confirm_frames=2, hold_frames=3), GestureConfig())
        self.assertEqual(core.update([self._analysis(0.5, 0.5)], 0.00, (1280, 720)), [])
        self.assertEqual(len(core.update([self._analysis(0.5, 0.5)], 0.03, (1280, 720))), 1)
        for k in range(3):                                  # held
            self.assertEqual(len(core.update([], 0.06 + k * 0.03, (1280, 720))), 1)
        self.assertEqual(core.update([], 0.20, (1280, 720)), [])   # gone

    def test_single_spurious_detection_not_reported(self):
        core = HandTrackerCore(TrackingConfig(confirm_frames=2), GestureConfig())
        self.assertEqual(core.update([self._analysis(0.3, 0.3)], 0.0, (1280, 720)), [])
        self.assertEqual(core.update([], 0.03, (1280, 720)), [])
        self.assertEqual(core.tracks, [])

    def test_two_hands_keep_their_identity(self):
        core = HandTrackerCore(TrackingConfig(confirm_frames=1), GestureConfig())
        ids = None
        for i in range(10):
            a = self._analysis(0.25 + 0.01 * i, 0.5, "Left")
            b = self._analysis(0.75 - 0.01 * i, 0.5, "Right")
            tracks = core.update([b, a] if i % 2 else [a, b], i / 30, (1280, 720))
            now = {t.last.obs.handedness: t.track_id for t in tracks}
            ids = ids or now
            self.assertEqual(now, ids)


class OutputInterfaceTests(unittest.TestCase):
    def test_empty_frame_result(self):
        r = FrameResult(0, 0, (640, 480))
        self.assertEqual(r.status, "NO HAND")
        self.assertIsNone(r.primary)
        self.assertEqual(r.to_dict()["hands"], [])

    def test_config_roundtrip(self):
        cfg = HandTrackingConfig()
        cfg.detector.max_hands = 1
        cfg.camera.width = 640
        again = HandTrackingConfig.from_dict(cfg.to_dict())
        self.assertEqual(again.detector.max_hands, 1)
        self.assertEqual(again.camera.width, 640)


class EvaluationTests(unittest.TestCase):
    def _rec(self, i, gt_h, gt_g, pred_h, pred_g):
        from core.hand_tracking.evaluation import FrameRecord
        tip = (10.0, 10.0) if pred_h else (None, None)
        return FrameRecord("c", i, i * 33, gt_h, gt_g, pred_h, pred_g, pred_g, None,
                           tip[0], tip[1], tip[0], tip[1], None, 20.0, 15.0)

    def test_detection_metrics(self):
        from core.hand_tracking import evaluation as ev
        recs = ([self._rec(i, 1, "OPEN", 1, "OPEN") for i in range(8)]       # TP 8
                + [self._rec(8, 1, "OPEN", 0, "")]                            # FN 1
                + [self._rec(9 + i, 0, "-", 0, "") for i in range(9)]         # TN 9
                + [self._rec(18, 0, "-", 1, "OPEN")])                         # FP 1
        d = ev.detection_metrics(recs)
        self.assertEqual((d["tp"], d["fn"], d["tn"], d["fp"]), (8, 1, 9, 1))
        self.assertAlmostEqual(d["precision"], 8 / 9)
        self.assertAlmostEqual(d["recall"], 8 / 9)
        self.assertAlmostEqual(d["false_positive_rate"], 1 / 10)

    def test_gesture_metrics_and_undefined_values(self):
        from core.hand_tracking import evaluation as ev
        recs = [self._rec(0, 1, "OPEN", 1, "OPEN"), self._rec(1, 1, "OPEN", 1, "UNKNOWN"),
                self._rec(2, 1, "CLOSED", 1, "OPEN")]
        g = ev.gesture_metrics(recs)
        self.assertAlmostEqual(g["accuracy"], 1 / 3)
        self.assertAlmostEqual(g["unknown_rate"], 1 / 3)
        self.assertIsNone(g["per_class"]["POINTING"]["recall"])     # no data -> n/a, never invented
        self.assertIsNone(ev.detection_metrics([])["precision"])

    def test_reaction_latency(self):
        from core.hand_tracking import evaluation as ev
        recs = [self._rec(i, 0, "-", 0, "") for i in range(5)]
        recs += [self._rec(5 + i, 1, "-", int(i >= 2), "") for i in range(10)]   # detected 2 frames late
        lat = ev.reaction_latencies(recs, 30.0)
        self.assertEqual(lat["appear"]["n"], 1)
        self.assertAlmostEqual(lat["appear"]["mean_ms"], 2 * 1000 / 30)


DATA = os.path.join(HERE, "data")
SAMPLES = {   # file: (expected number of hands, expected gesture of each hand or None)
    "pointing_up.jpg": (1, Gesture.POINTING),
    "thumbs_up.jpg": (1, Gesture.PARTIAL),
    "thumbs_down.jpg": (1, Gesture.PARTIAL),
    "victory.jpg": (1, Gesture.PARTIAL),
    "woman_hands.jpg": (2, None),
    "portrait.jpg": (0, None),          # cropped to head and shoulders: face only -> NO HAND
}
# the full portrait shows the hands resting on the crossed arms; keep only the
# head and shoulders (top 40 %) to get a true "face only" image
CROP_TOP = {"portrait.jpg": 0.40}


def _mediapipe_available():
    try:
        import mediapipe  # noqa: F401
        return True
    except Exception:
        return False


@unittest.skipUnless(_mediapipe_available(), "MediaPipe not installed")
class ImageTests(unittest.TestCase):
    def test_sample_images(self):
        import cv2
        from core.hand_tracking import HandTracker
        found = 0
        for name, (n_hands, gesture) in SAMPLES.items():
            path = os.path.join(DATA, name)
            if not os.path.exists(path):
                continue
            found += 1
            img = cv2.imread(path)
            if name in CROP_TOP:
                img = img[: int(img.shape[0] * CROP_TOP[name])]
            with HandTracker(HandTrackingConfig()) as tracker:
                for i in range(5):                 # a still image seen as a 5-frame video
                    res = tracker.process(img, i * 33)
            self.assertEqual(len(res.hands), n_hands, name)
            if gesture is not None:
                self.assertEqual(res.hands[0].gesture, gesture, name)
        if not found:
            self.skipTest("no sample images: run  python tools/hand_samples.py")


if __name__ == "__main__":
    unittest.main()
