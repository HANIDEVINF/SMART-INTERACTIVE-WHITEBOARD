"""Sample-image test and "minimum hand size" test (no camera needed).

    python tools/hand_samples.py                 # download samples, annotate them
    python tools/hand_samples.py --size-test     # + smallest detectable hand size
    python tools/hand_samples.py my_photo.jpg --size-test

1. Runs the full tracker on still images (MediaPipe sample photos: hands,
   gestures, a face without hands) and saves annotated copies in
   results/samples/.
2. ``--size-test``: each image is shrunk step by step and pasted in the
   middle of a grey 1280x720 frame, which simulates the hand moving away
   from the camera. For each image the smallest palm size (pixels) at which
   the hand is still detected, and at which the gesture is unchanged, is
   printed. With your camera's horizontal field of view (``--hfov``, often
   60-78 degrees for a webcam: see its datasheet) and resolution the
   palm size is converted into an approximate distance:
        distance = palm_length_m * f_px / palm_px,  f_px = (W/2) / tan(HFOV/2)
   This is an estimate from shrunk photos. The real limit must be measured
   with tools/hand_record.py --scenario distance (see the protocol).
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import urllib.request

import _common  # noqa: F401
import cv2
import numpy as np

from _common import APP_DIR, RESULTS_DIR, add_config_args, config_from_args
from core.hand_tracking import HandTracker
from core.hand_tracking.visualization import Visualizer

DATA_DIR = os.path.join(APP_DIR, "tests", "data")
SAMPLES = {
    "pointing_up.jpg": "https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/pointing_up.jpg",
    "thumbs_up.jpg": "https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/thumbs_up.jpg",
    "thumbs_down.jpg": "https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/thumbs_down.jpg",
    "victory.jpg": "https://storage.googleapis.com/mediapipe-tasks/gesture_recognizer/victory.jpg",
    "woman_hands.jpg": "https://storage.googleapis.com/mediapipe-tasks/hand_landmarker/woman_hands.jpg",
    "portrait.jpg": "https://storage.googleapis.com/mediapipe-assets/portrait.jpg",
}


def download_samples():
    os.makedirs(DATA_DIR, exist_ok=True)
    paths = []
    for name, url in SAMPLES.items():
        path = os.path.join(DATA_DIR, name)
        if not os.path.exists(path):
            try:
                urllib.request.urlretrieve(url, path)
                print("downloaded", name)
            except OSError as e:
                print("cannot download", name, e)
                continue
        paths.append(path)
    return paths


def analyse(cfg, img, frames=5):
    """A still image seen as a short video (lets the tracker confirm the hand)."""
    with HandTracker(cfg) as tracker:
        res = None
        for i in range(frames):
            res = tracker.process(img, i * 33)
    return res


def size_test(cfg, img, ref_gesture, frame_size=(1280, 720)):
    W, H = frame_size
    rows = []
    for scale in np.geomspace(1.0, 0.04, 28):
        small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        h, w = small.shape[:2]
        if w > W or h > H:
            f = min(W / w, H / h)
            small = cv2.resize(small, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            h, w = small.shape[:2]
        canvas = np.full((H, W, 3), 128, np.uint8)
        y0, x0 = (H - h) // 2, (W - w) // 2
        canvas[y0:y0 + h, x0:x0 + w] = small
        res = analyse(cfg, canvas)
        hand = res.primary
        rows.append((scale, hand.hand_size_px if hand else None, hand is not None,
                     hand.gesture.value if hand else "-"))
    detected = [r for r in rows if r[2]]
    min_det = min((r[1] for r in detected), default=None)
    same = [r for r in detected if r[3] == ref_gesture]
    min_ges = min((r[1] for r in same), default=None)
    return rows, min_det, min_ges


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_config_args(ap)
    ap.add_argument("images", nargs="*", help="images (default: the downloaded samples)")
    ap.add_argument("--size-test", action="store_true")
    ap.add_argument("--hfov", type=float, default=None, help="camera horizontal field of view (degrees)")
    ap.add_argument("--cam-width", type=int, default=1280, help="camera image width for the distance estimate")
    ap.add_argument("--palm-cm", type=float, default=9.0, help="real palm length (wrist - middle MCP), cm")
    args = ap.parse_args()
    cfg = config_from_args(args)
    paths = args.images or download_samples()
    out_dir = os.path.join(RESULTS_DIR, "samples")
    os.makedirs(out_dir, exist_ok=True)
    vis = Visualizer(cfg.display)
    for path in paths:
        img = cv2.imread(path)
        if img is None:
            print("cannot read", path)
            continue
        name = os.path.basename(path)
        if name == "portrait.jpg" and not args.images:
            # the full photo shows hands on the crossed arms: keep the head and
            # shoulders only, to test "face only -> NO HAND"
            img = img[: int(img.shape[0] * 0.40)]
            name = "portrait_face_only.jpg"
        res = analyse(cfg, img)
        desc = ", ".join(f"{h.handedness} {h.gesture.value} ({h.finger_count} fingers, "
                         f"{h.gesture_confidence * 100:.0f}%)" for h in res.hands) or "-"
        print(f"{name:18s} {res.status:14s} faces={len(res.faces_px)} rejected={len(res.rejected)}  {desc}")
        cv2.imwrite(os.path.join(out_dir, os.path.splitext(name)[0] + "_result.jpg"), vis.draw(img, res, 0.0))
        if args.size_test and res.primary is not None:
            rows, min_det, min_ges = size_test(cfg, img, res.primary.gesture.value)
            line = (f"   smallest palm still detected: {min_det:.0f} px" if min_det else "   not detected once pasted in the 1280x720 test frame") + \
                   (f", same gesture down to: {min_ges:.0f} px" if min_ges else "")
            if args.hfov and min_det:
                f_px = (args.cam_width / 2) / math.tan(math.radians(args.hfov / 2))
                d_det = args.palm_cm / 100 * f_px / min_det
                line += f"  -> approx. {d_det:.1f} m for detection"
                if min_ges:
                    line += f", {args.palm_cm / 100 * f_px / min_ges:.1f} m for the gesture"
                line += f" (HFOV {args.hfov} deg, {args.cam_width} px wide, palm {args.palm_cm} cm)"
            print(line)
    print("annotated images in", out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
