"""Pointer tracker: smoothing, jump rejection and loss handling.

Receives raw detections (camera pixels), maps them to board coordinates
through the homography, and produces a stable board-space pointer.

Smoothing: exponential moving average (EMA)

    p_smooth = alpha * p_new + (1 - alpha) * p_smooth

alpha close to 1 follows the marker tightly (more jitter), alpha close to
0 is very smooth but laggy.  The value is configurable.

Adaptive smoothing (One-Euro filter, Casiez et al. 2012): a fixed EMA
forces a trade-off -- strong smoothing removes hand tremor but makes the
pointer lag when the teacher moves quickly.  The One-Euro filter is an
EMA whose cut-off frequency grows with the pointer *speed*:

    cutoff = min_cutoff + beta * |speed|        alpha = 1 / (1 + tau / dt)

so a still hand is smoothed heavily (steady cursor for clicking) while a
fast gesture passes almost unfiltered (no lag when drawing).

Click look-back: pressing a remote button shakes the hand, so the pointer
at the instant of the key event is slightly off the target the user was
holding.  ``click_position`` returns where the pointer was a short moment
*before* the press (if it was roughly stationary), which removes that
systematic error.

Jump rejection: if a new sample is farther than ``max_jump`` pixels from
the current estimate it is ignored for one frame; if the *next* sample is
also far away the tracker accepts the new position (the marker really did
teleport, e.g. the teacher moved quickly).  This rejects single-frame
false detections without making fast motion impossible.

Loss handling: when the marker disappears the tracker keeps reporting the
last position for ``loss_timeout`` seconds (the pointer stays visible but
stops updating), then reports the pointer as lost.
"""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Optional

import numpy as np


class OneEuroFilter:
    """Speed-adaptive low-pass filter for 2-D points (see module docs)."""

    def __init__(self, min_cutoff: float = 1.5, beta: float = 0.02,
                 d_cutoff: float = 1.0):
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self.reset()

    def reset(self, value=None, t: float = 0.0) -> None:
        self._x = None if value is None else np.asarray(value, dtype=np.float64)
        self._dx = np.zeros(2)
        self._t = t

    @staticmethod
    def _alpha(dt: float, cutoff: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, value, t: float) -> np.ndarray:
        value = np.asarray(value, dtype=np.float64)
        if self._x is None:
            self._x, self._t = value.copy(), t
            return self._x.copy()
        dt = max(t - self._t, 1e-3)
        self._t = t
        # Smoothed speed estimate (px/s), itself low-passed.
        dx = (value - self._x) / dt
        a_d = self._alpha(dt, self.d_cutoff)
        self._dx = a_d * dx + (1.0 - a_d) * self._dx
        speed = float(np.linalg.norm(self._dx))
        cutoff = self.min_cutoff + self.beta * speed
        a = self._alpha(dt, cutoff)
        self._x = a * value + (1.0 - a) * self._x
        return self._x.copy()


class PointerTracker:
    def __init__(self, alpha: float = 0.45, max_jump: float = 250.0,
                 loss_timeout: float = 1.5, smoothing: str = "ema",
                 min_cutoff: float = 1.5, beta: float = 0.02):
        self.alpha = float(alpha)
        self.max_jump = float(max_jump)
        self.loss_timeout = float(loss_timeout)
        # "ema" (fixed alpha) or "one_euro" (speed-adaptive).
        self.smoothing = smoothing if smoothing in ("ema", "one_euro") else "ema"
        self._euro = OneEuroFilter(min_cutoff, beta)
        # (timestamp, x, y) of the recent smoothed positions (~2 s).
        self._history: deque = deque(maxlen=120)

        self._pos: Optional[np.ndarray] = None      # smoothed board pos
        self._pending_far: Optional[np.ndarray] = None
        self._last_seen: float = 0.0
        self._initialized = False

    # -- configuration -----------------------------------------------------

    def configure(self, alpha=None, max_jump=None, loss_timeout=None,
                  smoothing=None, min_cutoff=None, beta=None) -> None:
        if smoothing in ("ema", "one_euro"):
            self.smoothing = smoothing
        if min_cutoff is not None:
            self._euro.min_cutoff = float(min_cutoff)
        if beta is not None:
            self._euro.beta = float(beta)
        if alpha is not None:
            self.alpha = float(alpha)
        if max_jump is not None:
            self.max_jump = float(max_jump)
        if loss_timeout is not None:
            self.loss_timeout = float(loss_timeout)

    # -- main API ----------------------------------------------------------

    def update(self, board_point, now: Optional[float] = None) -> Optional[tuple[float, float]]:
        """Feed one board-space detection (or None) and get the pointer.

        Returns (x, y) in board coordinates, or None when the pointer is
        lost.  ``board_point`` may be a tuple/list/ndarray of 2 floats.
        """
        now = time.time() if now is None else now

        if board_point is None:
            return self._handle_loss(now)

        new = np.asarray(board_point, dtype=np.float64)

        if not self._initialized:
            self._pos = new.copy()
            self._initialized = True
            self._last_seen = now
            self._pending_far = None
            self._euro.reset(new, now)
            self._remember(now)
            return self._as_tuple(self._pos)

        dist = float(np.linalg.norm(new - self._pos))

        # Jump rejection: a single implausibly large step is ignored; two
        # consecutive far samples mean the marker really moved.
        if dist > self.max_jump:
            if self._pending_far is not None and \
                    float(np.linalg.norm(new - self._pending_far)) < self.max_jump:
                # Confirmed teleport: accept and re-anchor.
                self._pos = new.copy()
                self._pending_far = None
                self._euro.reset(new, now)
            else:
                self._pending_far = new.copy()
                self._last_seen = now
                return self._as_tuple(self._pos)
        else:
            self._pending_far = None

        if self.smoothing == "one_euro":
            self._pos = self._euro(new, now)
        else:  # fixed-gain exponential moving average
            self._pos = self.alpha * new + (1.0 - self.alpha) * self._pos
        self._last_seen = now
        self._remember(now)
        return self._as_tuple(self._pos)

    def current(self, now: Optional[float] = None) -> Optional[tuple[float, float]]:
        """Current estimate without feeding a new sample.

        Used on UI ticks where no new camera frame has arrived: returns the
        last position, or None once ``loss_timeout`` has elapsed.
        """
        now = time.time() if now is None else now
        return self._handle_loss(now)

    def click_position(self, lookback: float = 0.12, max_shift: float = 40.0,
                       now: Optional[float] = None
                       ) -> Optional[tuple[float, float]]:
        """Pointer position to use for a button press made *now*.

        Returns the position ``lookback`` seconds ago when it is within
        ``max_shift`` pixels of the current one (the hand was held still
        and only twitched when the button was pressed); otherwise the user
        was genuinely moving, so the current position is returned.
        """
        now = time.time() if now is None else now
        cur = self.current(now)
        if cur is None or lookback <= 0 or not self._history:
            return cur
        target = now - lookback
        past = None
        for t, x, y in self._history:        # oldest -> newest
            if t <= target:
                past = (x, y)
            else:
                break
        if past is None:
            return cur
        if math.hypot(past[0] - cur[0], past[1] - cur[1]) <= max_shift:
            return past
        return cur

    def _remember(self, now: float) -> None:
        self._history.append((now, float(self._pos[0]), float(self._pos[1])))

    def reset(self) -> None:
        """Forget the current position (e.g. after recalibration)."""
        self._history.clear()
        self._euro.reset()
        self._pos = None
        self._pending_far = None
        self._initialized = False
        self._last_seen = 0.0

    # -- internals ---------------------------------------------------------

    def _handle_loss(self, now: float) -> Optional[tuple[float, float]]:
        if not self._initialized:
            return None
        if now - self._last_seen <= self.loss_timeout:
            # Grace period: keep showing the last position.
            return self._as_tuple(self._pos)
        return None

    @staticmethod
    def _as_tuple(pos: np.ndarray) -> tuple[float, float]:
        return (float(pos[0]), float(pos[1]))
