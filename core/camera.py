"""Camera acquisition (OpenCV is used only to read frames from the device).

Two kinds of camera, chosen in Settings -> Camera:

* **PC camera**   - built-in / USB webcam, by index (0, 1, ...).
* **IP camera**   - network camera that streams RTSP, e.g. Dahua (often sold as "Alhua"):
                    rtsp://user:password@IP:554/cam/realmonitor?channel=1&subtype=0

Delay (live cameras): every live camera is read in a background thread that runs as fast
as the camera sends pictures and keeps only the NEWEST one. If the program reads slower
than the camera sends (detection + display take time), frames pile up in OpenCV / FFmpeg /
the driver and the picture ends up seconds late. The thread reads every frame (so nothing
piles up) and the program always takes the latest one; the frames it had no time for are
simply dropped. A network stream is reopened by itself after 4 s without frames (Wi-Fi
drop, camera reboot).
Biggest gain for an IP camera: the SUB-STREAM (704x576 instead of 2688x1520): ~10x less to
decode, and the hand detector works at 640 px anyway.
"""
from __future__ import annotations

import os
import threading
import time
from urllib.parse import quote

import cv2
import numpy as np

# FFmpeg options for RTSP: TCP (no corrupted frames), no input buffering, low-delay decoding,
# no waiting to re-order packets
RTSP_OPTIONS = "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay|max_delay;0|reorder_queue_size;0"
RECONNECT_AFTER_S = 4.0


def dahua_url(ip: str, user: str = "admin", password: str = "", channel: int = 1,
              substream: bool = False, port: int = 554) -> str:
    """RTSP address of a Dahua / Alhua IP camera (subtype 0 = main stream, 1 = lighter sub-stream).
    User name and password are percent-encoded: "p@ss" would otherwise break the address."""
    ip = str(ip).strip().strip("\"'").strip()          # a pasted address may carry quotes / spaces
    ip = ip.split("://")[-1].split("/")[0].split("@")[-1].split(":")[0]   # "rtsp://1.2.3.4:554/..." -> "1.2.3.4"
    cred = quote(user or "admin", safe="") + (":" + quote(password, safe="") if password else "")
    return (f"rtsp://{cred}@{ip}:{int(port)}/cam/realmonitor"
            f"?channel={int(channel)}&subtype={1 if substream else 0}")


def mask_url(url) -> str:
    """The address with the password hidden (safe to show on screen or in a report)."""
    url = str(url)
    if "://" in url and "@" in url.split("://", 1)[1]:
        head, rest = url.split("://", 1)
        cred, host = rest.rsplit("@", 1)
        return f"{head}://{cred.split(':', 1)[0]}:****@{host}"
    return url


def source_from_settings(cs: dict, password: str | None = None):
    """Camera source (index or address) from the camera settings.

    cs["type"]: "pc" (index) | "ip" (Dahua RTSP from ip / user / password).
    Anything else (old settings) -> PC camera."""
    kind = cs.get("type")
    if kind == "ip":
        pw = password if password is not None else (cs.get("password") or os.environ.get("CAMERA_PASSWORD", ""))
        return dahua_url(cs.get("ip", ""), cs.get("user", "admin"), pw, int(cs.get("channel", 1)),
                         bool(cs.get("substream", True)), int(cs.get("port", 554)))
    index = str(cs.get("index", cs.get("source", "0"))).strip()
    return index if index.lstrip("-").isdigit() else "0"


def describe_source(cs: dict) -> str:
    """Short human text for the status panel: 'PC camera 0', 'IP camera 192.168.1.108', ..."""
    kind = cs.get("type")
    if kind == "ip":
        return f"IP camera {cs.get('ip', '?')}" + (" (sub-stream)" if cs.get("substream", True) else " (main stream)")
    return f"PC camera {source_from_settings(cs)}"


class Camera:
    def __init__(self, source=0, width: int = 640, height: int = 480, mirror: bool = False):
        self.source = source
        self.width, self.height = width, height
        self.mirror = mirror
        self.cap: cv2.VideoCapture | None = None
        self.is_network = False
        self.fps = 0.0                   # pictures used by the program per second
        self.camera_fps = 0.0            # pictures received from the camera per second
        self._t_last = None
        self.error = ""
        self.reconnects = 0
        # live camera: background reader
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._run = False
        self._frame: np.ndarray | None = None
        self._stamp = 0
        self._last_read = 0
        self.last_frame_time = 0.0

    @staticmethod
    def parse_source(src):
        """'0' -> 0 (camera index), anything else -> network address (IP camera)."""
        if isinstance(src, int):
            return src
        s = str(src).strip()
        return int(s) if s.lstrip("-").isdigit() else s

    def _open_capture(self, src):
        if self.is_network:
            if str(src).lower().startswith("rtsp"):
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = RTSP_OPTIONS
            try:   # give up after 8 s instead of OpenCV's default 30 s when the address is wrong
                return cv2.VideoCapture(src, cv2.CAP_FFMPEG,
                                        [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 8000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000])
            except (cv2.error, TypeError, AttributeError):
                return cv2.VideoCapture(src)
        if os.name == "nt":
            return cv2.VideoCapture(src, cv2.CAP_DSHOW)   # DirectShow opens USB cameras much faster on Windows
        return cv2.VideoCapture(src)

    def open(self) -> bool:
        self.release()
        src = self.parse_source(self.source)
        self.is_network = isinstance(src, str) and "://" in src
        if isinstance(src, str) and not self.is_network:
            self.error = "no camera address - set it in Settings > Camera"
            return False
        self.cap = self._open_capture(src)
        if not self.cap or not self.cap.isOpened():
            if self.is_network:
                self.error = (f"cannot open {mask_url(src)} - check that the address opens in VLC "
                              "(Media > Open Network Stream), that the PC and the camera are on the same "
                              "network, and the user name / password")
            else:
                self.error = f"cannot open camera {src} - is it plugged in / used by another program?"
            self.release()
            return False
        try:
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)     # a request: many drivers ignore it
        except cv2.error:
            pass
        if not self.is_network:                         # a network stream decides its own size
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.error = ""
        self.last_frame_time = time.time()
        self._run = True                                # background reader (newest frame only)
        self._thread = threading.Thread(target=self._loop, daemon=True, name="camera-reader")
        self._thread.start()
        return True

    # -- live camera: read every frame, keep only the newest ----------------------------------
    def _loop(self):
        src = self.parse_source(self.source)
        t_prev = None
        while self._run:
            cap = self.cap
            ok, frame = cap.read() if cap is not None else (False, None)
            if not ok or frame is None:
                time.sleep(0.01)
                if (self.is_network and self._run
                        and time.time() - self.last_frame_time > RECONNECT_AFTER_S):
                    if cap is not None:
                        cap.release()
                    time.sleep(0.5)
                    self.cap = self._open_capture(src) if self._run else None
                    self.last_frame_time = time.time()
                    self.reconnects += 1
                continue
            now = time.time()
            self.last_frame_time = now
            if t_prev is not None and now > t_prev:
                rate = 1.0 / (now - t_prev)
                self.camera_fps = 0.9 * self.camera_fps + 0.1 * rate if self.camera_fps else rate
            t_prev = now
            with self._lock:                 # replace the previous picture: only the newest is kept
                self._frame = frame
                self._stamp += 1

    def _read_live(self):
        with self._lock:
            if self._frame is None or self._stamp == self._last_read:
                return None
            self._last_read = self._stamp
            return self._frame

    def seconds_without_frame(self) -> float:
        return time.time() - self.last_frame_time if self.last_frame_time else 0.0

    # -- reading ----------------------------------------------------------------------------------
    def read(self) -> tuple[bool, np.ndarray | None]:
        """(True, frame) or (False, None). For a live camera (False, None) also means
        "no NEW frame yet": wait a little and call again."""
        frame = self._read_live()
        if frame is None:
            lost = self.seconds_without_frame()
            if lost > 2.0:
                self.error = ("no picture from the network camera (reconnecting...)" if self.is_network
                              else "no frame received from the camera")
            return False, None
        self.error = ""
        if self.mirror:
            frame = frame[:, ::-1].copy()
        now = time.perf_counter()
        if self._t_last is not None:
            dt = now - self._t_last
            if dt > 0:
                self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt) if self.fps else 1.0 / dt
        self._t_last = now
        return True, frame

    @property
    def is_open(self) -> bool:
        return self.cap is not None and self.cap.isOpened()

    def release(self):
        self._run = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self.cap is not None:
            self.cap.release()
        self.cap = None
        self._frame = None
        self.fps = self.camera_fps = 0.0
        self._t_last = None
