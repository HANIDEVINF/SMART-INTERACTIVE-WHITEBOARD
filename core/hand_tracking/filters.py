"""Temporal stabilisation: position smoothing and gesture voting."""
from __future__ import annotations

import math
from collections import Counter, deque

import numpy as np

from .config import GestureConfig
from .types import Gesture


class OneEuroFilter2D:
    """One-Euro filter (Casiez, Roussel & Vogel, CHI 2012) on a 2-D point.

    An exponential low-pass filter whose cut-off frequency increases with the
    speed of the signal:  fc = min_cutoff + beta * |speed|.
    * hand still  -> low fc -> strong smoothing -> no jitter;
    * hand moving -> high fc -> little smoothing -> little lag.
    Time-based (uses real timestamps), so it behaves the same at 15 or 60 FPS.
    """

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.015, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.reset()

    def reset(self):
        self._x = None          # filtered value
        self._dx = np.zeros(2)  # filtered speed (px / s)
        self._t = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    @property
    def speed(self) -> np.ndarray:
        return self._dx.copy()

    def __call__(self, point, t: float) -> tuple[float, float]:
        x = np.asarray(point, dtype=float)
        if self._x is None or self._t is None:
            self._x, self._t = x, t
            return float(x[0]), float(x[1])
        dt = max(t - self._t, 1e-3)
        raw_speed = (x - self._x) / dt
        self._dx = self._dx + self._alpha(self.d_cutoff, dt) * (raw_speed - self._dx)
        cutoff = self.min_cutoff + self.beta * float(np.linalg.norm(self._dx))
        self._x = self._x + self._alpha(cutoff, dt) * (x - self._x)
        self._t = t
        return float(self._x[0]), float(self._x[1])


class GestureStabilizer:
    """Majority vote over the last N frames, with a short memory.

    * A new gesture is accepted only when it wins ``min_votes`` of the last
      ``window`` frames -> one wrong frame never changes the output.
    * With window = 5 and min_votes = 3, a real change is reported after
      3 frames (~100 ms at 30 FPS): fast changes stay visible.
    * UNKNOWN frames (motion blur, hidden fingers) do not vote; the last
      reliable gesture is kept for ``hold_ms`` and only then becomes UNKNOWN.
    The finger count is stabilised the same way.
    """

    def __init__(self, cfg: GestureConfig):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self._votes: deque = deque(maxlen=max(1, self.cfg.window))
        self._counts: deque = deque(maxlen=max(1, self.cfg.window))
        self.gesture = Gesture.UNKNOWN
        self.confidence = 0.0
        self.count = 0
        self._last_reliable_t: float | None = None

    def update(self, gesture: Gesture, conf: float, count: int | None, t: float):
        cfg = self.cfg
        self._votes.append((gesture, conf))
        if count is not None:
            self._counts.append(count)
        if gesture != Gesture.UNKNOWN:
            self._last_reliable_t = t

        known = [(g, c) for g, c in self._votes if g != Gesture.UNKNOWN]
        if known:
            best, votes = Counter(g for g, _ in known).most_common(1)[0]
            needed = min(cfg.min_votes, len(self._votes))
            if best != self.gesture and votes >= needed:
                self.gesture = best                      # confirmed change
            if self.gesture != Gesture.UNKNOWN:
                mine = [c for g, c in known if g == self.gesture]
                share = len(mine) / len(self._votes)
                self.confidence = float(np.mean(mine) * share) if mine else 0.0

        # no reliable frame for hold_ms -> give up the last gesture
        if self._last_reliable_t is None or (t - self._last_reliable_t) * 1000.0 > cfg.hold_ms:
            self.gesture, self.confidence = Gesture.UNKNOWN, 0.0

        if self._counts:
            best_count, votes = Counter(self._counts).most_common(1)[0]
            if best_count != self.count and votes >= min(cfg.min_votes, len(self._counts)):
                self.count = best_count
        return self.gesture, self.confidence, self.count
