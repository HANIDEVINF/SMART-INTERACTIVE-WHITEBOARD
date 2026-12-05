"""Landmark-based hand detection, tracking and gesture recognition.

Standalone module (MediaPipe Hand Landmarker + NumPy geometry). It does not
depend on the whiteboard interface; the whiteboard can consume it through
``HandTracker`` (full information) or ``adapter.LandmarkPointerDetector``
(drop-in replacement for the skin-colour detector).

    from core.hand_tracking import HandTracker, HandTrackingConfig
    with HandTracker(HandTrackingConfig()) as tracker:
        result = tracker.process(frame_bgr)
        hand = result.primary          # HandState or None

Files
    config.py         every parameter (resolution, max hands, thresholds)
    camera.py         camera / video initialisation
    detector.py       MediaPipe hand landmarker + face detector wrappers
    landmarks.py      21-point topology, geometric helpers
    validation.py     hand vs. face / object: rejection rules
    gestures.py       finger states, OPEN / CLOSED / PARTIAL / POINTING / UNKNOWN
    filters.py        One-Euro filter, gesture vote stabiliser
    tracker.py        identities, confirmation, hold, smoothing
    pipeline.py       HandTracker (puts everything together)
    types.py          output data classes (the public interface)
    visualization.py  drawing for the demo / evaluation tools
    adapter.py        bridge to the whiteboard's DetectionResult
"""
from .config import HandTrackingConfig
from .types import (FINGER_NAMES, STATUS_DETECTED, STATUS_NO_HAND, FingerState,
                    FrameResult, Gesture, HandState, TrackStatus)


def __getattr__(name):
    # HandTracker imports MediaPipe: load it lazily so that the data types and
    # the configuration can be used (and unit-tested) without MediaPipe.
    if name == "HandTracker":
        from .pipeline import HandTracker
        return HandTracker
    if name == "HandTrackingError":
        from .detector import HandTrackingError
        return HandTrackingError
    raise AttributeError(name)


__all__ = ["HandTracker", "HandTrackingConfig", "HandTrackingError", "FrameResult",
           "HandState", "FingerState", "Gesture", "TrackStatus", "FINGER_NAMES",
           "STATUS_DETECTED", "STATUS_NO_HAND"]
