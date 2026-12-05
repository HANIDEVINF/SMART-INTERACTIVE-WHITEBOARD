"""Evaluate the hand tracker on labelled recordings and write a report.

    python tools/hand_evaluate.py                          # every clip in recordings/
    python tools/hand_evaluate.py recordings/2026-12-06    # one folder
    python tools/hand_evaluate.py clip1.mp4 clip2.mp4 --save-video

For each clip (<name>.mp4 + <name>.labels.csv + <name>.json) the tracker is
run from scratch on every frame, with timestamps taken from the frame number
(so the result does not depend on the speed of the computer, except the
timing metrics). Output in results/eval_<date_time>/:

    report.md       tables to copy in the report (precision, recall, F1, FPR,
                    confusion matrix, FPS, latency, stability, per distance /
                    light / background / scenario)
    summary.json    the same numbers, machine-readable
    per_clip.csv    one line per clip
    frames.csv      one line per frame (ground truth next to the prediction)
    *_annotated.mp4 (with --save-video) the clips with the tracker overlay

Only what was recorded is reported. No number is estimated.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import platform
import sys
import time

import _common  # noqa: F401
import cv2

from _common import RECORDINGS_DIR, RESULTS_DIR, add_config_args, config_from_args
from core.hand_tracking import HandTracker
from core.hand_tracking import evaluation as ev
from core.hand_tracking.visualization import Visualizer


def find_clips(paths):
    clips = []
    for p in paths or [RECORDINGS_DIR]:
        if os.path.isdir(p):
            clips += sorted(glob.glob(os.path.join(p, "**", "*.mp4"), recursive=True))
        elif p.endswith(".mp4"):
            clips.append(p)
    # annotated outputs and clips without labels are skipped
    return [c for c in clips if not c.endswith("_annotated.mp4")
            and os.path.exists(os.path.splitext(c)[0] + ".labels.csv")]


def load_labels(path):
    with open(path, encoding="utf-8") as fh:
        return {int(r["frame"]): (int(r["hands"]), r["gesture"]) for r in csv.DictReader(fh)}


def run_clip(path, cfg, save_video, out_dir):
    base = os.path.splitext(path)[0]
    name = os.path.basename(base)
    labels = load_labels(base + ".labels.csv")
    meta = {}
    if os.path.exists(base + ".json"):
        with open(base + ".json", encoding="utf-8") as fh:
            meta = json.load(fh)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or meta.get("fps") or 30.0
    writer = None
    vis = Visualizer(cfg.display) if save_video else None
    records = []
    with HandTracker(cfg) as tracker:
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if i not in labels:
                i += 1
                continue
            res = tracker.process(frame, int(round(i * 1000.0 / fps)))
            gt_h, gt_g = labels[i]
            p = res.primary
            records.append(ev.FrameRecord(
                clip=name, frame=i, t_ms=res.timestamp_ms, gt_hands=gt_h, gt_gesture=gt_g,
                pred_hands=len(res.hands),
                pred_gesture=p.gesture.value if p else "", raw_gesture=p.raw_gesture.value if p else "",
                pred_count=p.finger_count if p else None,
                tip_x=p.index_tip_px[0] if p else None, tip_y=p.index_tip_px[1] if p else None,
                tip_raw_x=p.index_tip_raw_px[0] if p else None, tip_raw_y=p.index_tip_raw_px[1] if p else None,
                hand_size_px=p.hand_size_px if p else None,
                total_ms=res.total_ms, inference_ms=res.inference_ms))
            if save_video:
                img = vis.draw(frame, res, 1000.0 / max(res.total_ms, 1e-3),
                               [f"GT: {gt_h} hand(s) {gt_g}"])
                if writer is None:
                    writer = cv2.VideoWriter(os.path.join(out_dir, name + "_annotated.mp4"),
                                             cv2.VideoWriter_fourcc(*"mp4v"), fps,
                                             (img.shape[1], img.shape[0]))
                writer.write(img)
            i += 1
    cap.release()
    if writer is not None:
        writer.release()
    return name, meta, fps, records


def fmt(v, pct=False, digits=3):
    if v is None:
        return "n/a"
    if pct:
        return f"{100 * v:.1f} %"
    return f"{v:.{digits}f}" if isinstance(v, float) else str(v)


def table(rows, header):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def group_rows(groups):
    rows = []
    def sort_key(k):
        try:
            return (0, float(k))
        except ValueError:
            return (1, k)
    for key in sorted(groups, key=sort_key):
        recs = groups[key]
        d = ev.detection_metrics(recs)
        g = ev.gesture_metrics(recs)
        sizes = [r.hand_size_px for r in recs if r.hand_size_px]
        rows.append([key, d["frames"], fmt(d["precision"], True), fmt(d["recall"], True), fmt(d["f1"]),
                     fmt(d["false_positive_rate"], True), fmt(g["accuracy"], True),
                     f"{sorted(sizes)[len(sizes) // 2]:.0f}" if sizes else "n/a"])
    return rows


def write_report(out_dir, cfg, clips, all_records, per_clip, metas, fps_by_clip, ignore_ms):
    det = ev.detection_metrics(all_records)
    ges = ev.gesture_metrics(all_records)
    tim = ev.timing_metrics(all_records)
    by_clip = {c: [r for r in all_records if r.clip == c] for c in clips}
    for c, recs in by_clip.items():
        l = ev.reaction_latencies(recs, fps_by_clip[c])
        per_clip[c]["latency"] = l
    stab = [ev.stability_metrics(by_clip[c], fps_by_clip[c]) for c in clips]
    static = [ev.jitter_metrics(by_clip[c]) | {"clip": c} for c in clips
              if metas[c].get("motion") == "static" or metas[c].get("scenario") == "motion_static"]

    by_distance = ev.group_by(by_clip, metas, "distance_cm")
    summary = dict(
        generated=time.strftime("%Y-%m-%d %H:%M:%S"), platform=platform.platform(),
        clips=len(clips), frames=len(all_records), ignored_transition_ms=ignore_ms,
        config=cfg.to_dict(), detection=det, gestures=ges, timing=tim,
        max_reliable_distance_cm=ev.max_reliable_distance(by_distance, 0.9),
        max_reliable_distance_with_gestures_cm=ev.max_reliable_distance(by_distance, 0.9, 0.8),
        per_clip=per_clip, static_jitter=static)
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, default=str)

    md = [f"# Hand tracking evaluation - {summary['generated']}", "",
          f"{len(clips)} clips, {len(all_records)} frames, frames within {ignore_ms:.0f} ms of a "
          "ground-truth change ignored. Computer: " + platform.platform(), "",
          "## Detection (frame level)", "",
          table([[det["frames"], det["tp"], det["fp"], det["fn"], det["tn"], fmt(det["precision"], True),
                  fmt(det["recall"], True), fmt(det["f1"]), fmt(det["false_positive_rate"], True),
                  fmt(det["hand_count_accuracy"], True)]],
                ["frames", "TP", "FP", "FN", "TN", "Precision", "Recall", "F1", "FPR", "Hand count OK"]),
          "", "## Gestures (frames with a labelled gesture and a detected hand)", "",
          f"Accuracy {fmt(ges['accuracy'], True)}, macro F1 {fmt(ges['macro_f1'])}, "
          f"UNKNOWN answers {fmt(ges['unknown_rate'], True)} ({ges['frames']} frames).", "",
          table([[g, v["support"], fmt(v["precision"], True), fmt(v["recall"], True), fmt(v["f1"])]
                 for g, v in ges["per_class"].items()], ["gesture", "frames", "Precision", "Recall", "F1"]),
          "", "Confusion matrix (rows = truth, columns = prediction):", "",
          table([[g] + [ges["confusion"][g][p] for p in ev.PRED_CLASSES] for g in ev.GESTURES],
                ["truth \\ pred"] + list(ev.PRED_CLASSES)),
          "", "## Speed", ""]
    if tim:
        md.append(table([[fmt(tim["processing_fps"], digits=1), fmt(tim["mean_total_ms"], digits=1),
                          fmt(tim["p50_total_ms"], digits=1), fmt(tim["p95_total_ms"], digits=1),
                          fmt(tim["mean_inference_ms"], digits=1)]],
                        ["processing FPS", "mean ms/frame", "median", "95th pct", "model only (ms)"]))
        md.append("")
        md.append("Processing FPS = 1000 / mean processing time per frame on this computer "
                  "(the live FPS is also limited by the camera, typically 30).")
    md += ["", "## Reaction latency and stability", "",
           table([[c, per_clip[c]["latency"]["appear"]["n"], fmt(per_clip[c]["latency"]["appear"]["mean_ms"], digits=0),
                   per_clip[c]["latency"]["disappear"]["n"], fmt(per_clip[c]["latency"]["disappear"]["mean_ms"], digits=0),
                   fmt(s["raw_switches_per_s"], digits=2), fmt(s["stable_switches_per_s"], digits=2)]
                  for c, s in zip(clips, stab)],
                 ["clip", "appearances", "detect delay (ms)", "disappearances", "release delay (ms)",
                  "raw gesture switches/s", "stable switches/s"]),
           "", "Detect delay: time between the labelled appearance of a hand and its report "
           "(includes the confirmation frames). Release delay includes the deliberate hold."]
    if static:
        md += ["", "## Jitter (hand held still)", "",
               table([[s["clip"], s["frames"], fmt(s["raw_std_px"], digits=2), fmt(s["smoothed_std_px"], digits=2)]
                      for s in static], ["clip", "frames", "raw index tip std (px)", "smoothed std (px)"])]
    header = ["value", "frames", "Precision", "Recall", "F1", "FPR", "Gesture acc.", "median palm px"]
    for key, title in (("distance_cm", "distance (cm)"), ("light", "light"), ("background", "background"),
                       ("scenario", "scenario"), ("glove", "glove")):
        groups = ev.group_by(by_clip, metas, key)
        if groups:
            md += ["", f"## By {title}", "", table(group_rows(groups), header)]
    if by_distance:
        md += ["", f"Largest recorded distance with recall >= 90 %: "
               f"{fmt(summary['max_reliable_distance_cm'], digits=0)} cm; with gesture accuracy >= 80 % too: "
               f"{fmt(summary['max_reliable_distance_with_gestures_cm'], digits=0)} cm "
               "(only recorded distances are considered)."]
    md += ["", "## Per clip", "",
           table([[c, m["frames"], m["meta"].get("scenario", ""), m["meta"].get("distance_cm", ""),
                   m["meta"].get("light", ""), fmt(m["detection"]["recall"], True),
                   fmt(m["detection"]["false_positive_rate"], True), fmt(m["gestures"]["accuracy"], True)]
                  for c, m in per_clip.items()],
                 ["clip", "frames", "scenario", "distance", "light", "Recall", "FPR", "Gesture acc."])]
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_config_args(ap)
    ap.add_argument("paths", nargs="*", help="clips (.mp4) or folders (default: recordings/)")
    ap.add_argument("--ignore-transition-ms", type=float, default=200.0,
                    help="ignore frames this close to a ground-truth change (default 200)")
    ap.add_argument("--save-video", action="store_true", help="write annotated videos")
    ap.add_argument("--out", help="output folder")
    args = ap.parse_args()
    cfg = config_from_args(args)
    cfg.camera.mirror = False           # recordings are already stored as seen by the tracker
    clips = find_clips(args.paths)
    if not clips:
        print("No labelled clip found. Record some with tools/hand_record.py")
        return 1
    out_dir = args.out or os.path.join(RESULTS_DIR, "eval_" + time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(out_dir, exist_ok=True)

    all_records, per_clip, metas, fps_by_clip, names = [], {}, {}, {}, []
    for path in clips:
        print("evaluating", path)
        name, meta, fps, recs = run_clip(path, cfg, args.save_video, out_dir)
        ev.mark_transitions(recs, fps, args.ignore_transition_ms)
        names.append(name)
        metas[name], fps_by_clip[name] = meta, fps
        per_clip[name] = dict(meta=meta, frames=len(recs), detection=ev.detection_metrics(recs),
                              gestures=ev.gesture_metrics(recs), timing=ev.timing_metrics(recs))
        all_records += recs

    with open(os.path.join(out_dir, "frames.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(all_records[0].to_dict()) if all_records else ["clip"])
        w.writeheader()
        for r in all_records:
            w.writerow(r.to_dict())
    with open(os.path.join(out_dir, "per_clip.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["clip", "scenario", "distance_cm", "light", "background", "frames", "precision",
                    "recall", "f1", "fpr", "gesture_accuracy", "mean_ms"])
        for c, m in per_clip.items():
            d, g, t = m["detection"], m["gestures"], m["timing"]
            w.writerow([c, m["meta"].get("scenario"), m["meta"].get("distance_cm"), m["meta"].get("light"),
                        m["meta"].get("background"), m["frames"], d["precision"], d["recall"], d["f1"],
                        d["false_positive_rate"], g["accuracy"], t.get("mean_total_ms")])
    s = write_report(out_dir, cfg, names, all_records, per_clip, metas, fps_by_clip, args.ignore_transition_ms)
    d = s["detection"]
    print(f"\nprecision {fmt(d['precision'], True)}  recall {fmt(d['recall'], True)}  F1 {fmt(d['f1'])}  "
          f"FPR {fmt(d['false_positive_rate'], True)}  gesture accuracy {fmt(s['gestures']['accuracy'], True)}")
    print("report:", os.path.join(out_dir, "report.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
