"""Evaluation metrics (pure Python / NumPy, no camera, no MediaPipe).

Everything is computed from per-frame records: ground truth (from the
labelled recordings) next to the tracker output. Nothing is estimated or
assumed: when a metric cannot be computed (e.g. no negative frame for the
false-positive rate) it is reported as None ("n/a").

Definitions (frame level, "positive" = at least one hand present)
    precision = TP / (TP + FP)      share of "hand detected" frames that really had a hand
    recall    = TP / (TP + FN)      share of hand frames where a hand was detected
    F1        = 2 P R / (P + R)
    FPR       = FP / (FP + TN)      share of no-hand frames (face only, objects...)
                                    wrongly reported as a hand
Gestures are scored on frames with a labelled gesture where a hand was
detected (detection errors are already counted above); UNKNOWN is kept as a
predicted class so that "no answer" is visible and never counted as correct.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass

import numpy as np

GESTURES = ("OPEN", "CLOSED", "PARTIAL", "POINTING")
PRED_CLASSES = GESTURES + ("UNKNOWN",)


@dataclass
class FrameRecord:
    clip: str
    frame: int
    t_ms: int
    gt_hands: int
    gt_gesture: str               # one of GESTURES or "-" (not evaluated)
    pred_hands: int
    pred_gesture: str             # stabilised gesture of the primary hand ("" if none)
    raw_gesture: str
    pred_count: int | None
    tip_x: float | None
    tip_y: float | None
    tip_raw_x: float | None
    tip_raw_y: float | None
    hand_size_px: float | None
    total_ms: float
    inference_ms: float
    ignore: bool = False          # transition frame, excluded from the scores

    def to_dict(self):
        return asdict(self)


def _div(a, b):
    return None if b == 0 else a / b


def mark_transitions(records: list[FrameRecord], fps: float, ignore_ms: float):
    """Ignore the frames within ``ignore_ms`` of a ground-truth change: the
    exact frame where a hand "appears" is ambiguous, even for a human."""
    if ignore_ms <= 0:
        return
    k = int(round(ignore_ms * fps / 1000.0))
    changes = [i for i in range(1, len(records))
               if (records[i].gt_hands, records[i].gt_gesture) != (records[i - 1].gt_hands, records[i - 1].gt_gesture)]
    for c in changes:
        for j in range(max(0, c - k), min(len(records), c + k)):
            records[j].ignore = True


def detection_metrics(records) -> dict:
    tp = fp = fn = tn = count_ok = n = 0
    for r in records:
        if r.ignore:
            continue
        n += 1
        gt, pred = r.gt_hands > 0, r.pred_hands > 0
        tp += gt and pred
        fp += (not gt) and pred
        fn += gt and not pred
        tn += (not gt) and not pred
        count_ok += r.gt_hands == r.pred_hands
    p, rc = _div(tp, tp + fp), _div(tp, tp + fn)
    f1 = None if p is None or rc is None or p + rc == 0 else 2 * p * rc / (p + rc)
    return dict(frames=n, tp=tp, fp=fp, fn=fn, tn=tn, precision=p, recall=rc, f1=f1,
                false_positive_rate=_div(fp, fp + tn), accuracy=_div(tp + tn, n),
                hand_count_accuracy=_div(count_ok, n))


def gesture_metrics(records) -> dict:
    conf = {g: {p: 0 for p in PRED_CLASSES} for g in GESTURES}
    for r in records:
        if r.ignore or r.gt_hands == 0 or r.gt_gesture not in GESTURES or r.pred_hands == 0:
            continue
        pred = r.pred_gesture if r.pred_gesture in PRED_CLASSES else "UNKNOWN"
        conf[r.gt_gesture][pred] += 1
    n = sum(sum(row.values()) for row in conf.values())
    per_class = {}
    for g in GESTURES:
        tp = conf[g][g]
        support = sum(conf[g].values())
        predicted = sum(conf[x][g] for x in GESTURES)
        p, rc = _div(tp, predicted), _div(tp, support)
        f1 = None if p is None or rc is None or p + rc == 0 else 2 * p * rc / (p + rc)
        per_class[g] = dict(support=support, precision=p, recall=rc, f1=f1)
    f1s = [v["f1"] for v in per_class.values() if v["support"] and v["f1"] is not None]
    correct = sum(conf[g][g] for g in GESTURES)
    unknown = sum(conf[g]["UNKNOWN"] for g in GESTURES)
    return dict(frames=n, accuracy=_div(correct, n), macro_f1=float(np.mean(f1s)) if f1s else None,
                unknown_rate=_div(unknown, n), per_class=per_class, confusion=conf)


def timing_metrics(records) -> dict:
    tot = np.array([r.total_ms for r in records], float)
    inf = np.array([r.inference_ms for r in records], float)
    if not len(tot):
        return {}
    return dict(frames=len(tot),
                mean_total_ms=float(tot.mean()), p50_total_ms=float(np.percentile(tot, 50)),
                p95_total_ms=float(np.percentile(tot, 95)), max_total_ms=float(tot.max()),
                mean_inference_ms=float(inf.mean()),
                processing_fps=float(1000.0 / tot.mean()) if tot.mean() > 0 else None)


def reaction_latencies(records, fps: float) -> dict:
    """Delay between a ground-truth change and the tracker output following it.

    appear    : GT 0 -> >=1 hands, frames until pred_hands >= 1
    disappear : GT >=1 -> 0 hands, frames until pred_hands == 0 (includes the
                deliberate hold of a few frames)
    """
    appear, disappear, missed = [], [], 0
    for i in range(1, len(records)):
        prev, cur = records[i - 1].gt_hands, records[i].gt_hands
        if (prev == 0) == (cur == 0):
            continue
        want_hand = cur > 0
        j = i
        while j < len(records) and (records[j].gt_hands > 0) == want_hand:
            if (records[j].pred_hands > 0) == want_hand:
                break
            j += 1
        if j < len(records) and (records[j].gt_hands > 0) == want_hand:
            (appear if want_hand else disappear).append((j - i) * 1000.0 / fps)
        else:
            missed += 1
    def stats(v):
        return dict(n=len(v), mean_ms=float(np.mean(v)) if v else None,
                    max_ms=float(np.max(v)) if v else None)
    return dict(appear=stats(appear), disappear=stats(disappear), never_followed=missed)


def stability_metrics(records, fps: float) -> dict:
    """Gesture changes per second while the true gesture does not change.
    Compares the raw per-frame gesture to the stabilised output."""
    raw_sw = stable_sw = frames = 0
    for a, b in zip(records, records[1:]):
        if a.ignore or b.ignore or a.gt_gesture not in GESTURES or b.gt_gesture != a.gt_gesture:
            continue
        if a.pred_hands == 0 or b.pred_hands == 0:
            continue
        frames += 1
        raw_sw += a.raw_gesture != b.raw_gesture
        stable_sw += a.pred_gesture != b.pred_gesture
    seconds = frames / fps if fps else 0
    return dict(frames=frames, raw_switches_per_s=_div(raw_sw, seconds),
                stable_switches_per_s=_div(stable_sw, seconds))


def jitter_metrics(records) -> dict:
    """Pointer jitter on a hand held still: standard deviation (px) of the
    index tip around its mean, raw landmark vs. smoothed output."""
    pts = [(r.tip_x, r.tip_y, r.tip_raw_x, r.tip_raw_y) for r in records
           if not r.ignore and r.tip_x is not None and r.gt_hands > 0]
    if len(pts) < 10:
        return dict(frames=len(pts), smoothed_std_px=None, raw_std_px=None)
    a = np.array(pts, float)
    sm = float(np.sqrt(a[:, 0].var() + a[:, 1].var()))
    raw = float(np.sqrt(a[:, 2].var() + a[:, 3].var()))
    return dict(frames=len(pts), smoothed_std_px=sm, raw_std_px=raw)


def group_by(records_by_clip: dict, meta_by_clip: dict, key: str) -> dict:
    groups = defaultdict(list)
    for clip, recs in records_by_clip.items():
        value = meta_by_clip.get(clip, {}).get(key)
        if value in (None, "", "unspecified"):
            continue
        groups[str(value)].extend(recs)
    return groups


def max_reliable_distance(by_distance: dict, min_recall=0.9, min_gesture_acc=None):
    """Largest recorded distance where recall >= min_recall (and gesture
    accuracy >= min_gesture_acc if given). Only distances actually recorded
    are considered: nothing is extrapolated."""
    best = None
    for d, recs in by_distance.items():
        det = detection_metrics(recs)
        if det["recall"] is None or det["recall"] < min_recall:
            continue
        if min_gesture_acc is not None:
            acc = gesture_metrics(recs)["accuracy"]
            if acc is None or acc < min_gesture_acc:
                continue
        dist = float(d)
        best = dist if best is None else max(best, dist)
    return best
