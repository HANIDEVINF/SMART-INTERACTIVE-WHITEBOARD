"""camera.py - Acquisition video : camera du PC, camera externe (USB) ou camera de telephone.

  pc    : camera integree (index 0)
  usb   : camera externe (index 1, 2, 3) - inclut un telephone vu comme webcam (DroidCam USB, Phone Link...)
  phone : flux reseau du telephone (IP Webcam, DroidCam Wi-Fi...) : http://IP:PORT/video

Un thread lit en continu et ne garde que la DERNIERE image (pas de retard accumule, l'interface
ne se bloque pas si le flux est lent). Les images sont reduites a CAM_W de large au maximum, pour que
la detection ait la meme vitesse quelle que soit la camera.
"""
import json
import os
import sys
import threading
import time
import cv2
import config as C

KINDS = ("pc", "usb", "phone")
LABELS = {"pc": "PC camera", "usb": "USB camera", "phone": "Phone camera"}


def default_settings():
    return {"kind": "pc", "pc_index": C.CAMERA_INDEX, "usb_index": 1, "url": ""}


def load_settings():
    s = default_settings()
    if os.path.exists(C.CAMERA_FILE):
        try:
            with open(C.CAMERA_FILE) as f:
                s.update(json.load(f))
        except (OSError, ValueError):
            pass
    if s.get("kind") not in KINDS:
        s["kind"] = "pc"
    return s


def save_settings(s):
    try:
        with open(C.CAMERA_FILE, "w") as f:
            json.dump(s, f, indent=2)
    except OSError:
        pass


def normalize_url(text):
    """'192.168.1.20:8080' -> 'http://192.168.1.20:8080/video'."""
    t = (text or "").strip()
    if not t:
        return ""
    if "://" not in t:
        t = "http://" + t
    if "/" not in t.split("://", 1)[1]:
        t += "/video"
    return t


def _open_index(index):
    backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform.startswith("win") else [cv2.CAP_ANY]
    for be in backends:
        cap = cv2.VideoCapture(index, be)
        if cap.isOpened():
            return cap
        cap.release()
    return None


def _open_url(url):
    try:                     # delais courts : un telephone injoignable ne doit pas bloquer 30 s
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                                                     cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
    except Exception:
        cap = cv2.VideoCapture(url)
    if cap.isOpened():
        return cap
    cap.release()
    return None


class Camera:
    def __init__(self, settings):
        self.kind = settings.get("kind", "pc")
        self.cap, self.label, self.key = None, "", ""
        if self.kind == "phone":
            url = normalize_url(settings.get("url", ""))
            if not url:
                raise RuntimeError("No phone address (Camera > Phone camera)")
            self.cap = _open_url(url)
            if self.cap is None:
                raise RuntimeError(f"Cannot reach the phone stream {url} (same Wi-Fi? app started?)")
            self.label, self.key = f"Phone camera ({url})", f"phone:{url}"
        elif self.kind == "usb":
            first = int(settings.get("usb_index", 1))
            pc = int(settings.get("pc_index", 0))
            for idx in dict.fromkeys([first, 1, 2, 3]):
                if idx == pc:
                    continue
                self.cap = _open_index(idx)
                if self.cap is not None:
                    self.label, self.key = f"USB camera (index {idx})", f"usb:{idx}"
                    break
            if self.cap is None:
                raise RuntimeError("No external camera found (index 1-3): plug it in, or pick PC camera")
        else:
            idx = int(settings.get("pc_index", 0))
            self.cap = _open_index(idx)
            if self.cap is None:
                raise RuntimeError(f"Cannot open the PC camera (index {idx}): used by another app?")
            self.label, self.key = f"PC camera (index {idx})", f"pc:{idx}"
        if self.kind != "phone":
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, C.CAM_W)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, C.CAM_H)
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._lock = threading.Lock()
        self._frame, self._id, self._stop, self._fails = None, 0, False, 0
        self.lost = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    @staticmethod
    def _prepare(f):
        h, w = f.shape[:2]
        if w > C.CAM_W:
            f = cv2.resize(f, (C.CAM_W, max(1, int(h * C.CAM_W / w))), interpolation=cv2.INTER_AREA)
        return f

    def _loop(self):
        while not self._stop:
            ok, f = self.cap.read()
            if ok and f is not None:
                f = self._prepare(f)
                with self._lock:
                    self._frame, self._id = f, self._id + 1
                self._fails = 0
            else:
                self._fails += 1
                self.lost = self._fails > 100
                time.sleep(0.02)

    @property
    def frame_id(self):
        return self._id

    def read(self):
        """Derniere image BGR (H,W,3) uint8, ou None s'il n'y en a pas encore."""
        with self._lock:
            return self._frame

    def release(self):
        self._stop = True
        self._thread.join(timeout=2.0)
        if self.cap is not None:
            self.cap.release()
