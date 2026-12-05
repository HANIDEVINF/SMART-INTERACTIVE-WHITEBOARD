"""Shared helpers for the hand-tracking tools (paths, config from CLI)."""
from __future__ import annotations

import argparse
import os
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(TOOLS_DIR)
sys.path.insert(0, APP_DIR)

from core.hand_tracking.config import HandTrackingConfig  # noqa: E402

DEFAULT_CONFIG = os.path.join(APP_DIR, "config", "hand_tracking.json")
RECORDINGS_DIR = os.path.join(APP_DIR, "recordings")
RESULTS_DIR = os.path.join(APP_DIR, "results")

# ground-truth gesture labels used by the recorder / labeller / evaluator
GESTURE_LABELS = ("OPEN", "CLOSED", "PARTIAL", "POINTING")
NO_LABEL = "-"          # hand present, gesture not evaluated


def add_config_args(ap: argparse.ArgumentParser):
    ap.add_argument("--config", default=DEFAULT_CONFIG, help="JSON configuration file")
    ap.add_argument("--source", help="camera index (0, 1, ...) or video file")
    ap.add_argument("--width", type=int, help="requested camera width")
    ap.add_argument("--height", type=int, help="requested camera height")
    ap.add_argument("--max-hands", type=int, help="maximum number of hands")
    ap.add_argument("--mirror", dest="mirror", action="store_true", default=None, help="mirror the camera")
    ap.add_argument("--no-mirror", dest="mirror", action="store_false", help="do not mirror the camera")
    ap.add_argument("--low-light", action="store_true", help="CLAHE contrast enhancement")
    ap.add_argument("--no-face-check", action="store_true", help="disable the face guard")
    ap.add_argument("--min-detection", type=float, help="MediaPipe min detection confidence")


def config_from_args(args) -> HandTrackingConfig:
    cfg = HandTrackingConfig.load(args.config)
    if args.source is not None:
        cfg.camera.source = str(args.source)
    if args.width:
        cfg.camera.width = args.width
    if args.height:
        cfg.camera.height = args.height
    if args.max_hands:
        cfg.detector.max_hands = args.max_hands
    if args.mirror is not None:
        cfg.camera.mirror = args.mirror
    if args.low_light:
        cfg.detector.enhance_low_light = True
    if args.no_face_check:
        cfg.validation.face_check = False
    if args.min_detection is not None:
        cfg.detector.min_detection_confidence = args.min_detection
    return cfg
