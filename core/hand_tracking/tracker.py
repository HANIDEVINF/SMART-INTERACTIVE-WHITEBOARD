"""Multi-hand tracking: identities, confirmation, short memory, smoothing.

For each frame the validated observations are matched to the existing
tracks (greedy nearest neighbour on the palm centre, the classic choice for
a few objects that move little between two frames). Then:

* an unmatched observation starts a *tentative* track;
* a track is *confirmed* (reported) after ``confirm_frames`` consecutive
  detections -> a single spurious detection is never reported;
* a confirmed track that is missed is kept ``hold_frames`` frames with its
  last state (status HELD) -> a one-frame miss (motion blur) does not make
  the pointer disappear; after that it is deleted (hand really gone);
* each track owns two One-Euro filters (palm centre, index tip) and a
  gesture stabiliser, reset when the track is created.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .config import GestureConfig, TrackingConfig
from .filters import GestureStabilizer, OneEuroFilter2D
from .landmarks import HandObservation
from .types import FingerState, Gesture


@dataclass
class FrameAnalysis:
    """Per-frame analysis of one observation, computed before tracking."""
    obs: HandObservation
    fingers: list[FingerState]
    gesture: Gesture
    gesture_conf: float
    count: int | None


@dataclass
class Track:
    track_id: int
    palm_filter: OneEuroFilter2D
    tip_filter: OneEuroFilter2D
    stabilizer: GestureStabilizer
    last: FrameAnalysis | None = None
    hits: int = 0                 # consecutive frames with a detection
    misses: int = 0               # consecutive frames without
    age: int = 0                  # frames since creation
    confirmed: bool = False
    palm: tuple[float, float] = (0.0, 0.0)
    tip: tuple[float, float] = (0.0, 0.0)
    gesture: Gesture = Gesture.UNKNOWN
    gesture_conf: float = 0.0
    count: int = 0
    history: list = field(default_factory=list)   # recent smoothed index-tip points


class HandTrackerCore:
    def __init__(self, tcfg: TrackingConfig, gcfg: GestureConfig):
        self.tcfg, self.gcfg = tcfg, gcfg
        self.tracks: list[Track] = []
        self._next_id = 1

    def reset(self):
        self.tracks.clear()

    def _new_track(self) -> Track:
        t = self.tcfg
        tr = Track(self._next_id,
                   OneEuroFilter2D(t.palm_min_cutoff, t.palm_beta),
                   OneEuroFilter2D(t.tip_min_cutoff, t.tip_beta),
                   GestureStabilizer(self.gcfg))
        self._next_id += 1
        return tr

    def _match(self, analyses: list[FrameAnalysis], diag: float):
        """Greedy assignment: closest (track, observation) pairs first."""
        pairs = []
        for ti, tr in enumerate(self.tracks):
            for oi, a in enumerate(analyses):
                d = math.dist(tr.palm, a.obs.palm_center_px) / diag
                if tr.last is not None and tr.last.obs.handedness != a.obs.handedness:
                    d += 0.05     # small penalty: handedness can flip, so not forbidden
                if d <= self.tcfg.max_match_distance:
                    pairs.append((d, ti, oi))
        pairs.sort()
        used_t, used_o, matches = set(), set(), []
        for _, ti, oi in pairs:
            if ti not in used_t and oi not in used_o:
                used_t.add(ti)
                used_o.add(oi)
                matches.append((ti, oi))
        return matches, used_t, used_o

    def update(self, analyses: list[FrameAnalysis], t: float, image_size) -> list[Track]:
        """Update with this frame's observations; returns the confirmed tracks."""
        diag = math.hypot(*image_size)
        matches, used_t, used_o = self._match(analyses, diag)

        for ti, oi in matches:
            self._apply(self.tracks[ti], analyses[oi], t)
        for ti, tr in enumerate(self.tracks):
            if ti not in used_t:
                tr.hits = 0
                tr.misses += 1
                tr.age += 1
        for oi, a in enumerate(analyses):
            if oi not in used_o:
                tr = self._new_track()
                self._apply(tr, a, t)
                self.tracks.append(tr)

        # delete tracks that are gone (tentative ones at the first miss)
        self.tracks = [tr for tr in self.tracks
                       if tr.misses == 0 or (tr.confirmed and tr.misses <= self.tcfg.hold_frames)]
        return [tr for tr in self.tracks if tr.confirmed]

    def _apply(self, tr: Track, a: FrameAnalysis, t: float):
        tr.last = a
        tr.hits += 1
        tr.misses = 0
        tr.age += 1
        if tr.hits >= self.tcfg.confirm_frames:
            tr.confirmed = True
        tr.palm = tr.palm_filter(a.obs.palm_center_px, t)
        tr.tip = tr.tip_filter(a.obs.index_tip_px, t)
        tr.gesture, tr.gesture_conf, tr.count = tr.stabilizer.update(a.gesture, a.gesture_conf, a.count, t)
        tr.history.append(tr.tip)
        del tr.history[:-64]
