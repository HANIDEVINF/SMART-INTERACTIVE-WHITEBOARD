"""Hand detection + landmark extraction with MediaPipe Hand Landmarker.

MediaPipe Hand Landmarker (Google) is a two-stage neural pipeline:

1. **Palm detector** (BlazePalm, SSD-like CNN). It looks for *palms*, not
   whole hands: a palm is a rigid, nearly square object, much easier to
   detect than an articulated hand, and it is clearly different from a face.
   It runs on the full image only when no hand is being tracked.
2. **Hand landmark model** (CNN regression). On a crop around the palm it
   predicts 21 anatomical key points in image coordinates (x, y, relative z),
   the same 21 points in metric 3-D ("world landmarks"), a *hand presence*
   score and the handedness (left / right).

In VIDEO mode the landmarks of frame t give the crop for frame t+1
(tracking), so the palm detector is skipped while the presence score stays
above ``min_tracking_confidence``: this is both faster and more stable.

This file only wraps the library and converts its output to plain NumPy
(:class:`HandObservation`); all decisions are taken in the other modules.
"""
from __future__ import annotations

import os
import time
import urllib.request

import cv2
import numpy as np

from .config import (FACE_MODEL_FILE, HAND_MODEL_FILE, DetectorConfig,
                     HandTrackingConfig, ValidationConfig)
from .landmarks import HandObservation

MODEL_URLS = {
    HAND_MODEL_FILE: "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
                     "hand_landmarker/float16/latest/hand_landmarker.task",
    FACE_MODEL_FILE: "https://storage.googleapis.com/mediapipe-models/face_detector/"
                     "blaze_face_short_range/float16/latest/blaze_face_short_range.tflite",
}


class HandTrackingError(RuntimeError):
    """Raised with a human-readable message (missing library, model, ...)."""


def _import_mediapipe():
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
    except ImportError as e:  # pragma: no cover - depends on the installation
        raise HandTrackingError(
            "MediaPipe is not installed. Run:  python -m pip install mediapipe\n"
            f"(import error: {e})") from e
    return mp, BaseOptions, vision


def ensure_model(path: str) -> str:
    """Return ``path``; download the official model there if it is missing."""
    if os.path.exists(path):
        return path
    url = MODEL_URLS.get(os.path.basename(path))
    if url is None:
        raise HandTrackingError(f"model file not found: {path}")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        print(f"[hand_tracking] downloading {os.path.basename(path)} ...")
        urllib.request.urlretrieve(url, path + ".part")
        os.replace(path + ".part", path)
    except OSError as e:
        raise HandTrackingError(f"model file not found and download failed: {path}\n{e}") from e
    return path


def _base_options(BaseOptions, model_path: str, use_gpu: bool):
    delegate = BaseOptions.Delegate.GPU if use_gpu else BaseOptions.Delegate.CPU
    # the model is passed as bytes, not as a path: MediaPipe cannot open paths
    # containing non-ASCII characters on Windows (e.g. "Bureau\\Projet é")
    with open(model_path, "rb") as fh:
        return BaseOptions(model_asset_buffer=fh.read(), delegate=delegate)


class LowLightEnhancer:
    """CLAHE (Contrast Limited Adaptive Histogram Equalisation) on the L channel
    of the LAB image: raises local contrast in dark images without changing
    colours. Optional, because it costs ~2 ms and is useless in good light."""

    def __init__(self, clip: float = 2.0):
        self._clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))

    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
        lab[:, :, 0] = self._clahe.apply(lab[:, :, 0])
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


class MediaPipeHandDetector:
    """Runs the hand landmark model on BGR frames, returns HandObservations."""

    def __init__(self, cfg: DetectorConfig, model_path: str):
        self.cfg = cfg
        self.mp, BaseOptions, vision = _import_mediapipe()
        model_path = ensure_model(model_path)
        def options(gpu):
            return vision.HandLandmarkerOptions(
                base_options=_base_options(BaseOptions, model_path, gpu),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=int(cfg.max_hands),
                min_hand_detection_confidence=float(cfg.min_detection_confidence),
                min_hand_presence_confidence=float(cfg.min_presence_confidence),
                min_tracking_confidence=float(cfg.min_tracking_confidence))
        try:
            self._landmarker = vision.HandLandmarker.create_from_options(options(cfg.use_gpu))
            self.delegate = "GPU" if cfg.use_gpu else "CPU"
        except Exception:
            if not cfg.use_gpu:
                raise
            # GPU delegate not available (e.g. on Windows) -> CPU
            self._landmarker = vision.HandLandmarker.create_from_options(options(False))
            self.delegate = "CPU"
        self._enhance = LowLightEnhancer(cfg.clahe_clip) if cfg.enhance_low_light else None
        self._last_ts = -1
        self.last_inference_ms = 0.0

    def detect(self, frame_bgr: np.ndarray, timestamp_ms: int) -> list[HandObservation]:
        h, w = frame_bgr.shape[:2]
        if self._enhance is not None:
            frame_bgr = self._enhance(frame_bgr)
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        # VIDEO mode requires strictly increasing timestamps
        ts = max(int(timestamp_ms), self._last_ts + 1)
        self._last_ts = ts
        t0 = time.perf_counter()
        result = self._landmarker.detect_for_video(image, ts)
        self.last_inference_ms = (time.perf_counter() - t0) * 1000.0

        observations = []
        for i, lms in enumerate(result.hand_landmarks):
            norm = np.array([[p.x, p.y, p.z] for p in lms], dtype=float)
            world = None
            if result.hand_world_landmarks and i < len(result.hand_world_landmarks):
                world = np.array([[p.x, p.y, p.z] for p in result.hand_world_landmarks[i]], dtype=float)
            cat = result.handedness[i][0] if result.handedness and i < len(result.handedness) else None
            observations.append(HandObservation(
                landmarks_norm=norm, world=world,
                handedness=(cat.category_name if cat else "Unknown") or "Unknown",
                handedness_score=float(cat.score) if cat else 0.0,
                image_size=(w, h)))
        return observations

    def close(self):
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


class MediaPipeFaceDetector:
    """BlazeFace short-range face detector (MediaPipe Face Detector).

    Used only as a *safety check*: a hand candidate lying on a face must have
    a high hand score to be accepted (see validation.py). Faces are also drawn
    in the demo so that tests "face only" / "hand + face" can be checked
    visually."""

    def __init__(self, cfg: ValidationConfig, model_path: str):
        self.mp, BaseOptions, vision = _import_mediapipe()
        model_path = ensure_model(model_path)
        self._detector = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
            base_options=_base_options(BaseOptions, model_path, False),
            running_mode=vision.RunningMode.IMAGE,
            min_detection_confidence=float(cfg.face_min_confidence)))

    def detect(self, frame_bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        res = self._detector.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb))
        boxes = []
        for d in res.detections:
            b = d.bounding_box
            boxes.append((int(b.origin_x), int(b.origin_y),
                          int(b.origin_x + b.width), int(b.origin_y + b.height)))
        return boxes

    def close(self):
        if self._detector is not None:
            self._detector.close()
            self._detector = None


def create_detectors(cfg: HandTrackingConfig):
    hand = MediaPipeHandDetector(cfg.detector, cfg.hand_model_path())
    face = None
    if cfg.validation.face_check:
        try:
            face = MediaPipeFaceDetector(cfg.validation, cfg.face_model_path())
        except HandTrackingError as e:
            print(f"[hand_tracking] face check disabled: {e}")
    return hand, face
