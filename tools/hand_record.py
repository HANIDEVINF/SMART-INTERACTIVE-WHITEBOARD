"""Record labelled test clips (video + per-frame ground truth + metadata).

    python tools/hand_record.py --list
    python tools/hand_record.py --scenario face_only
    python tools/hand_record.py --scenario distance --distance 100 --light normal
    python tools/hand_record.py --scenario gesture_sequence --seconds 20

Each clip is saved in recordings/<date>/ as
    <name>.mp4           the raw frames (as the tracker sees them, mirror applied)
    <name>.labels.csv    frame, t_ms, hands, gesture   (ground truth)
    <name>.json          metadata: scenario, distance, light, background, camera...

Keys (the label applies from the current frame on)
    space   start (after a 3 s countdown) / stop recording
    0       no hand              1 / 2   one / two hands
    o c p i gesture OPEN / CLOSED / PARTIAL / POINTING     u  gesture not evaluated
    q / Esc quit

The label is shown in big letters: keep it equal to what is really in front
of the camera. Labels can be corrected later with tools/hand_label.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import sys
import time

import _common  # noqa: F401
import cv2

from _common import NO_LABEL, RECORDINGS_DIR, add_config_args, config_from_args
from core.hand_tracking import HandTracker
from core.hand_tracking.camera import CameraError, VideoSource
from core.hand_tracking.detector import HandTrackingError
from core.hand_tracking.visualization import Visualizer
from protocol import SCENARIOS, describe

GESTURE_KEYS = {ord("o"): "OPEN", ord("c"): "CLOSED", ord("p"): "PARTIAL", ord("i"): "POINTING",
                ord("u"): NO_LABEL}


def draw_label(img, hands, gesture, recording, countdown, elapsed):
    h, w = img.shape[:2]
    text = "NO HAND" if hands == 0 else f"{hands} HAND{'S' if hands > 1 else ''}  {gesture}"
    colour = (60, 60, 230) if recording else (200, 200, 200)
    cv2.rectangle(img, (0, h - 60), (w, h), (30, 30, 30), -1)
    cv2.putText(img, f"GT: {text}", (16, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
    if countdown > 0:
        cv2.putText(img, str(countdown), (w // 2 - 30, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 4, (0, 200, 255), 8)
    status = f"REC {elapsed:5.1f}s" if recording else "space = record"
    cv2.circle(img, (w - 200, h - 30), 10, colour, -1)
    cv2.putText(img, status, (w - 180, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.8, colour, 2, cv2.LINE_AA)


class ClipWriter:
    def __init__(self, folder, name, size, fps, meta):
        os.makedirs(folder, exist_ok=True)
        self.base = os.path.join(folder, name)
        self.video = cv2.VideoWriter(self.base + ".mp4", cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        if not self.video.isOpened():
            raise RuntimeError(f"cannot write {self.base}.mp4")
        self.csv_file = open(self.base + ".labels.csv", "w", newline="", encoding="utf-8")
        self.csv = csv.writer(self.csv_file)
        self.csv.writerow(["frame", "t_ms", "hands", "gesture"])
        self.meta = meta
        self.fps = fps
        self.n = 0

    def write(self, frame, hands, gesture):
        self.video.write(frame)
        self.csv.writerow([self.n, int(round(self.n * 1000.0 / self.fps)), hands, gesture])
        self.n += 1

    def close(self, measured_fps):
        self.video.release()
        self.csv_file.close()
        self.meta.update(frames=self.n, measured_fps=round(measured_fps, 2))
        with open(self.base + ".json", "w", encoding="utf-8") as fh:
            json.dump(self.meta, fh, indent=2)
        print(f"saved {self.base}.mp4 ({self.n} frames)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_config_args(ap)
    ap.add_argument("--list", action="store_true", help="list the protocol scenarios")
    ap.add_argument("--scenario", default="one_hand", help="scenario name (see --list) or free text")
    ap.add_argument("--distance", type=float, default=None, help="hand-camera distance in cm")
    ap.add_argument("--light", default="normal", help="normal | low | strong")
    ap.add_argument("--background", default="unspecified", help="light | dark | skin-like | busy")
    ap.add_argument("--glove", action="store_true")
    ap.add_argument("--notes", default="")
    ap.add_argument("--seconds", type=float, default=0, help="stop automatically after N seconds")
    ap.add_argument("--no-preview", action="store_true", help="do not run the tracker while recording")
    ap.add_argument("--out", default=None, help="output folder (default recordings/<date>)")
    args = ap.parse_args()
    if args.list:
        print(describe())
        return 0
    cfg = config_from_args(args)
    scen = SCENARIOS.get(args.scenario, {})
    hands, gesture = scen.get("label", (1, NO_LABEL))

    try:
        cam = VideoSource(cfg.camera).open()
        tracker = None if args.no_preview else HandTracker(cfg)
    except (CameraError, HandTrackingError) as e:
        print(f"ERROR: {e}")
        return 1
    vis = Visualizer(cfg.display)
    folder = args.out or os.path.join(RECORDINGS_DIR, time.strftime("%Y-%m-%d"))
    win = "Record test clip"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    writer, countdown_end, rec_start = None, None, 0.0
    try:
        while True:
            frame = cam.read()
            if frame is None:
                print("no frame (camera disconnected / end of video)")
                break
            now = time.perf_counter()
            countdown = 0
            if countdown_end is not None:
                countdown = int(countdown_end - now) + 1
                if now >= countdown_end:
                    countdown_end, countdown = None, 0
                    fw, fh = frame.shape[1], frame.shape[0]
                    fps = cam.native_fps if cam.native_fps > 1 else (cam.fps_measured or 30.0)
                    name = f"{args.scenario}_{time.strftime('%H%M%S')}"
                    meta = dict(scenario=args.scenario, description=scen.get("desc", ""),
                                distance_cm=args.distance, light=args.light, background=args.background,
                                glove=args.glove, motion=scen.get("motion", ""), notes=args.notes,
                                resolution=[fw, fh], fps=fps, camera=str(cfg.camera.source),
                                mirror=cfg.camera.mirror, recorded=time.strftime("%Y-%m-%d %H:%M:%S"),
                                platform=platform.platform())
                    writer = ClipWriter(folder, name, (fw, fh), fps, meta)
                    rec_start = now
            if writer is not None:
                writer.write(frame, hands, gesture)
                if args.seconds and now - rec_start >= args.seconds:
                    writer.close(cam.fps_measured)
                    writer = None
            if tracker is not None:
                res = tracker.process(frame)
                img = vis.draw(frame, res, cam.fps_measured)
            else:
                img = frame.copy()
            draw_label(img, hands, gesture, writer is not None, countdown,
                       now - rec_start if writer else 0.0)
            cv2.imshow(win, img)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord(" "):
                if writer is not None:
                    writer.close(cam.fps_measured)
                    writer = None
                elif countdown_end is None:
                    countdown_end = time.perf_counter() + 3.0
            elif key == ord("0"):
                hands, gesture = 0, NO_LABEL
            elif key in (ord("1"), ord("2")):
                hands = key - ord("0")
            elif key in GESTURE_KEYS:
                gesture = GESTURE_KEYS[key]
                hands = max(hands, 1)
    finally:
        if writer is not None:
            writer.close(cam.fps_measured)
        if tracker is not None:
            tracker.close()
        cam.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
