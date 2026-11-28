"""Exponential moving average + 'hold' logic so the cursor neither jitters nor jumps."""
from core.types import PointerState, Status


class PointerSmoother:
    def __init__(self, cfg):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self._x = self._y = None
        self._last_valid = None

    def update(self, raw):
        t = raw.timestamp
        if raw.status == Status.TRACKING:
            if self._x is None:                       # first sample: no history, no lag
                self._x, self._y = raw.x, raw.y
            else:                                     # EMA: new = a*measure + (1-a)*old
                a = self.cfg.alpha
                self._x = a * raw.x + (1 - a) * self._x
                self._y = a * raw.y + (1 - a) * self._y
            self._last_valid = t
            return PointerState(self._x, self._y, raw.confidence, Status.TRACKING, t)
        if self._x is not None and t - self._last_valid <= self.cfg.hold_seconds:
            return PointerState(self._x, self._y, 0.0, Status.HELD, t)   # keep last position
        self.reset()                                  # after the hold time: forget history
        return PointerState(None, None, 0.0, Status.LOST, t)
