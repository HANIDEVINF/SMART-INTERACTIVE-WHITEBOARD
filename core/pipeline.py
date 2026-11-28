"""Worker thread: source -> detector -> smoother. The GUI only reads the latest result."""
import threading
import time


class Pipeline(threading.Thread):
    MAX_FAILED_READS = 30

    def __init__(self, source, detector, smoother):
        super().__init__(daemon=True)
        self.source, self.detector, self.smoother = source, detector, smoother
        self._stop_evt = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self.error = ""
        self._fps = 0.0

    def run(self):
        failures, last = 0, time.monotonic()
        while not self._stop_evt.is_set():
            ok, frame = self.source.read()
            if not ok:
                failures += 1
                if failures >= self.MAX_FAILED_READS:
                    self.error = "Camera stopped delivering frames."
                    return
                time.sleep(0.01)
                continue
            failures = 0
            now = time.monotonic()
            raw = self.detector.detect(frame, now)
            state = self.smoother.update(raw)
            self._fps = 0.9 * self._fps + 0.1 / max(now - last, 1e-6)
            last = now
            with self._lock:   # overwrite the single "latest" slot: slow GUI = dropped frames, no lag
                self._latest = (frame, self.detector.last_mask, state, self._fps)

    def snapshot(self):
        with self._lock:
            return self._latest

    def stop(self):
        self._stop_evt.set()
        self.join(timeout=1.0)
        self.source.close()
