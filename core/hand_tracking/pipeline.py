"""HandTracker: the single entry point of the module.

    tracker = HandTracker(HandTrackingConfig())
    result = tracker.process(frame_bgr)          # FrameResult
    if result.primary is not None:
        x, y = result.primary.index_tip_px
        print(result.primary.gesture, result.primary.finger_count)
    tracker.close()

Pipeline for each frame
    1. detection + landmarks ........ detector.MediaPipeHandDetector
    2. face boxes (every N frames) .. detector.MediaPipeFaceDetector
    3. candidate validation ......... validation.validate
    4. finger states + gesture ...... gestures.finger_states / classify
    5. tracking, smoothing, voting .. tracker.HandTrackerCore
    6. output ....................... types.FrameResult / HandState
"""
from __future__ import annotations

import time

import numpy as np

from .config import HandTrackingConfig
from .detector import create_detectors
from .gestures import classify, finger_states
from .tracker import FrameAnalysis, HandTrackerCore, Track
from .types import FrameResult, HandState, RejectedCandidate, TrackStatus
from .validation import validate


class HandTracker:
    def __init__(self, config: HandTrackingConfig | None = None):
        self.config = config or HandTrackingConfig()
        self._hand_detector, self._face_detector = create_detectors(self.config)
        self._core = HandTrackerCore(self.config.tracking, self.config.gesture)
        self._frame_index = 0
        self._faces: list = []
        self._t0 = time.perf_counter()

    # -- context manager -------------------------------------------------------
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self._hand_detector:
            self._hand_detector.close()
            self._hand_detector = None
        if self._face_detector:
            self._face_detector.close()
            self._face_detector = None

    def reset(self):
        """Forget every hand (e.g. after a cut in a video)."""
        self._core.reset()

    @property
    def tracks(self) -> list[Track]:
        return self._core.tracks

    # -- main entry point --------------------------------------------------------
    def process(self, frame_bgr: np.ndarray, timestamp_ms: int | None = None) -> FrameResult:
        """Analyse one BGR frame.

        ``timestamp_ms``: capture time in milliseconds. Leave None for a live
        camera (wall clock is used); give frame_index * 1000 / fps for a video
        file so that the result does not depend on the processing speed.
        """
        t_start = time.perf_counter()
        if timestamp_ms is None:
            timestamp_ms = int((t_start - self._t0) * 1000.0)
        t = timestamp_ms / 1000.0
        h, w = frame_bgr.shape[:2]
        cfg = self.config

        observations = self._hand_detector.detect(frame_bgr, timestamp_ms)
        result = FrameResult(self._frame_index, int(timestamp_ms), (w, h),
                             raw_detections=len(observations),
                             inference_ms=self._hand_detector.last_inference_ms,
                             primary_hand=cfg.tracking.primary_hand)

        # face boxes: refreshed every N frames (faces move slowly)
        if self._face_detector is not None and \
                self._frame_index % max(1, cfg.validation.face_every_n_frames) == 0:
            self._faces = self._face_detector.detect(frame_bgr)
        result.faces_px = list(self._faces)

        analyses = []
        for obs in observations:
            ok, reason = validate(obs, self._faces, cfg.validation)
            if not ok:
                result.rejected.append(RejectedCandidate(obs.bbox_px, reason, obs.handedness_score))
                continue
            fingers = finger_states(obs, cfg.gesture)
            gesture, conf, count = classify(fingers, obs.hand_size_px, obs.handedness_score, cfg.gesture)
            analyses.append(FrameAnalysis(obs, fingers, gesture, conf, count))

        for tr in self._core.update(analyses, t, (w, h)):
            result.hands.append(self._to_state(tr, w, h))
        result.hands.sort(key=lambda s: s.track_id)
        result.total_ms = (time.perf_counter() - t_start) * 1000.0
        self._frame_index += 1
        return result

    @staticmethod
    def _to_state(tr: Track, w: int, h: int) -> HandState:
        a = tr.last
        obs = a.obs
        held = tr.misses > 0
        speed = tr.tip_filter.speed
        return HandState(
            track_id=tr.track_id,
            status=TrackStatus.HELD if held else TrackStatus.TRACKING,
            handedness=obs.handedness,
            detection_confidence=obs.handedness_score * (0.6 if held else 1.0),
            bbox_px=obs.bbox_px,
            palm_center_px=tr.palm, index_tip_px=tr.tip,
            palm_center_raw_px=obs.palm_center_px, index_tip_raw_px=obs.index_tip_px,
            palm_center_norm=(tr.palm[0] / w, tr.palm[1] / h),
            index_tip_norm=(tr.tip[0] / w, tr.tip[1] / h),
            hand_size_px=obs.hand_size_px,
            landmarks_px=obs.landmarks_px, world_landmarks=obs.world,
            fingers=tuple(a.fingers),
            finger_count=tr.count, raw_finger_count=a.count,
            gesture=tr.gesture, gesture_confidence=tr.gesture_conf, raw_gesture=a.gesture,
            velocity_px_s=(float(speed[0]), float(speed[1])),
            age_frames=tr.age, frames_since_seen=tr.misses)
