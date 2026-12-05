"""Check / correct the ground-truth labels of a recorded clip, frame by frame.

    python tools/hand_label.py recordings/2026-12-06/enter_exit_101500.mp4

Keys
    space   play / pause            , .   previous / next frame
    [ ]     -10 / +10 frames        Home  first frame
    0 1 2   number of hands         o c p i u   gesture (u = not evaluated)
            -> a label key changes the current frame AND every following frame
               up to the next place where the label already changed
    w       save                    q / Esc  save and quit
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

import _common  # noqa: F401
import cv2

from _common import NO_LABEL

GESTURE_KEYS = {ord("o"): "OPEN", ord("c"): "CLOSED", ord("p"): "PARTIAL", ord("i"): "POINTING",
                ord("u"): NO_LABEL}


def load_labels(path, n):
    labels = [(1, NO_LABEL)] * n
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                i = int(row["frame"])
                if i < n:
                    labels[i] = (int(row["hands"]), row["gesture"])
    return labels


def save_labels(path, labels, fps):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "t_ms", "hands", "gesture"])
        for i, (h, g) in enumerate(labels):
            w.writerow([i, int(round(i * 1000.0 / fps)), h, g])
    print("saved", path)


def relabel(labels, i, new):
    """Change the segment that starts at frame i (same old label) to ``new``."""
    old = labels[i]
    j = i
    while j < len(labels) and labels[j] == old:
        labels[j] = new
        j += 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    args = ap.parse_args()
    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print("cannot open", args.video)
        return 1
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(f)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.release()
    label_path = os.path.splitext(args.video)[0] + ".labels.csv"
    labels = load_labels(label_path, len(frames))
    i, playing, win = 0, False, "Label clip"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    while frames:
        img = frames[i].copy()
        h, g = labels[i]
        txt = "NO HAND" if h == 0 else f"{h} HAND{'S' if h > 1 else ''}  {g}"
        cv2.rectangle(img, (0, 0), (img.shape[1], 50), (30, 30, 30), -1)
        cv2.putText(img, f"frame {i + 1}/{len(frames)}   GT: {txt}", (12, 34),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
        # timeline: colour per label
        bar_y = img.shape[0] - 14
        for k in range(0, len(frames), max(1, len(frames) // img.shape[1] + 1)):
            x = int(k * img.shape[1] / len(frames))
            c = (60, 60, 230) if labels[k][0] == 0 else (80, 200, 60)
            cv2.line(img, (x, bar_y), (x, img.shape[0]), c, 2)
        cv2.line(img, (int(i * img.shape[1] / len(frames)), bar_y - 6),
                 (int(i * img.shape[1] / len(frames)), img.shape[0]), (255, 255, 255), 2)
        cv2.imshow(win, img)
        key = cv2.waitKey(int(1000 / fps) if playing else 0) & 0xFF
        if playing and key == 255:
            i = min(i + 1, len(frames) - 1)
            playing = i < len(frames) - 1
            continue
        if key in (ord("q"), 27):
            break
        if key == ord(" "):
            playing = not playing
        elif key == ord("."):
            i = min(i + 1, len(frames) - 1)
        elif key == ord(","):
            i = max(i - 1, 0)
        elif key == ord("]"):
            i = min(i + 10, len(frames) - 1)
        elif key == ord("["):
            i = max(i - 10, 0)
        elif key == 80:      # Home
            i = 0
        elif key == ord("0"):
            relabel(labels, i, (0, NO_LABEL))
        elif key in (ord("1"), ord("2")):
            relabel(labels, i, (key - ord("0"), labels[i][1]))
        elif key in GESTURE_KEYS:
            relabel(labels, i, (max(1, labels[i][0]), GESTURE_KEYS[key]))
        elif key == ord("w"):
            save_labels(label_path, labels, fps)
    save_labels(label_path, labels, fps)
    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
