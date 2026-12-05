"""Real-time demo / test interface of the hand-tracking module.

    python tools/hand_demo.py                       # webcam 0, 1280x720
    python tools/hand_demo.py --source 1 --width 640 --height 480
    python tools/hand_demo.py --source recordings/xxx/clip.mp4
    python tools/hand_demo.py --log run.jsonl       # one JSON line per frame

Keys
    q / Esc   quit                 space   pause
    l         landmarks on/off     b       boxes on/off
    f         faces on/off         t       trail on/off
    c         low-light (CLAHE) on/off (restarts the tracker)
    s         save a screenshot    r       start / stop recording the raw video
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import _common  # noqa: F401  (sets sys.path)
import cv2

from _common import RECORDINGS_DIR, add_config_args, config_from_args
from core.hand_tracking import HandTracker
from core.hand_tracking.camera import CameraError, VideoSource
from core.hand_tracking.detector import HandTrackingError
from core.hand_tracking.visualization import Visualizer


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_config_args(ap)
    ap.add_argument("--log", help="write every FrameResult as JSON lines to this file")
    args = ap.parse_args()
    cfg = config_from_args(args)

    try:
        cam = VideoSource(cfg.camera).open()
        tracker = HandTracker(cfg)
    except (CameraError, HandTrackingError) as e:
        print(f"ERROR: {e}")
        return 1
    w, h = cam.resolution
    print(f"source {cfg.camera.source}: {w}x{h} (requested {cfg.camera.width}x{cfg.camera.height}), "
          f"camera FPS {cam.native_fps:.0f}")
    vis = Visualizer(cfg.display)
    log = open(args.log, "w", encoding="utf-8") if args.log else None
    writer, rec_path = None, None
    paused, frame, res = False, None, None
    fps, t_prev = 0.0, time.perf_counter()

    cv2.namedWindow(cfg.display.window_name, cv2.WINDOW_NORMAL)
    try:
        while True:
            if not paused or frame is None:
                frame = cam.read()
                if frame is None:
                    if cam.is_file:
                        print("end of video")
                    else:
                        print("ERROR: no frame from the camera (disconnected?)")
                    break
                res = tracker.process(frame, cam.timestamp_ms())
                now = time.perf_counter()
                inst = 1.0 / max(now - t_prev, 1e-6)
                fps = inst if fps == 0 else 0.9 * fps + 0.1 * inst
                t_prev = now
                if log:
                    log.write(json.dumps(res.to_dict()) + "\n")
                if writer is not None:
                    writer.write(frame)
            extra = []
            if writer is not None:
                extra.append(f"REC  {os.path.basename(rec_path)}")
            if cfg.detector.enhance_low_light:
                extra.append("low-light enhancement ON")
            if paused:
                extra.append("PAUSED")
            img = vis.draw(frame, res, fps, extra)
            cv2.imshow(cfg.display.window_name, img)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if cv2.getWindowProperty(cfg.display.window_name, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key == ord(" "):
                paused = not paused
            elif key == ord("l"):
                cfg.display.draw_landmarks = not cfg.display.draw_landmarks
            elif key == ord("b"):
                cfg.display.draw_bbox = not cfg.display.draw_bbox
            elif key == ord("f"):
                cfg.display.draw_faces = not cfg.display.draw_faces
            elif key == ord("t"):
                cfg.display.draw_trail = not cfg.display.draw_trail
            elif key == ord("c"):
                cfg.detector.enhance_low_light = not cfg.detector.enhance_low_light
                tracker.close()
                tracker = HandTracker(cfg)
            elif key == ord("s"):
                path = f"hand_demo_{time.strftime('%Y%m%d_%H%M%S')}.png"
                cv2.imwrite(path, img)
                print("saved", path)
            elif key == ord("r"):
                if writer is None:
                    os.makedirs(RECORDINGS_DIR, exist_ok=True)
                    rec_path = os.path.join(RECORDINGS_DIR, f"demo_{time.strftime('%Y%m%d_%H%M%S')}.mp4")
                    writer = cv2.VideoWriter(rec_path, cv2.VideoWriter_fourcc(*"mp4v"),
                                             max(10.0, min(60.0, fps or 30.0)), (frame.shape[1], frame.shape[0]))
                    print("recording", rec_path)
                else:
                    writer.release()
                    writer = None
                    print("saved", rec_path)
    finally:
        if writer is not None:
            writer.release()
        if log:
            log.close()
        tracker.close()
        cam.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
