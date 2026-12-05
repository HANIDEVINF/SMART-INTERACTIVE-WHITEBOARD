# ============================================================
# hand_tracking.py : stabilisation (position, geste, apparition/disparition)
#  - OneEuroFilter : lisse la position sans trop de retard
#  - GestureStabilizer : evite le scintillement des gestes
#  - TrackManager : confirme les mains, les suit, les garde un instant
# HandState = la SORTIE du module (ce que lisent les autres modules).
# ============================================================
import math
from dataclasses import dataclass, field
from typing import Optional, Tuple
import numpy as np
from hand_gestures import UNKNOWN, GestureResult

# Indices MediaPipe des bouts de doigts : pouce, index, majeur, annulaire, auriculaire
BOUTS_DOIGTS = (4, 8, 12, 16, 20)


class OneEuroFilter:
    """Filtre passe-bas adaptatif : fort a l'arret (peu de tremblement),
    faible en mouvement rapide (peu de retard)."""

    def __init__(self, min_cutoff, beta, dcutoff):
        self.min_cutoff, self.beta, self.dcutoff = min_cutoff, beta, dcutoff
        self.t = self.x = None
        self.dx = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, t):
        if self.t is None:
            self.t, self.x = t, x
            return x
        dt = max(t - self.t, 1e-3)
        dx = (x - self.x) / dt
        a_d = self._alpha(self.dcutoff, dt)
        self.dx = a_d * dx + (1 - a_d) * self.dx
        a = self._alpha(self.min_cutoff + self.beta * abs(self.dx), dt)
        self.x = a * x + (1 - a) * self.x
        self.t = t
        return self.x


class PointFilter:
    def __init__(self, cfg):
        args = (cfg.euro_min_cutoff, cfg.euro_beta, cfg.euro_dcutoff)
        self.fx, self.fy = OneEuroFilter(*args), OneEuroFilter(*args)

    def __call__(self, pt, t):
        return (self.fx(float(pt[0]), t), self.fy(float(pt[1]), t))


class GestureStabilizer:
    """Un nouveau geste doit etre vu 'switch_frames' fois de suite pour etre adopte.
    UNKNOWN ne remplace pas le geste stable avant 'gesture_hold_s' secondes."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.stable, self.conf = UNKNOWN, 0.0
        self.candidat, self.n = None, 0
        self.dernier_fiable = None

    def update(self, geste, conf, t):
        if geste != UNKNOWN:
            self.dernier_fiable = t
            if geste == self.stable:
                self.candidat, self.n, self.conf = None, 0, conf
            else:
                self.n = self.n + 1 if geste == self.candidat else 1
                self.candidat = geste
                if self.n >= self.cfg.switch_frames or self.stable == UNKNOWN:
                    self.stable, self.conf, self.candidat, self.n = geste, conf, None, 0
        elif self.dernier_fiable is None or t - self.dernier_fiable > self.cfg.gesture_hold_s:
            self.stable, self.conf, self.candidat, self.n = UNKNOWN, 0.0, None, 0
        return self.stable, self.conf


@dataclass
class Detection:
    """Une main brute detectee dans UNE image (avant suivi)."""
    pts: np.ndarray            # (21, 3) pixels
    score: float
    gesture: GestureResult
    outside_ratio: float
    w: int
    h: int

    @property
    def centre_norm(self):
        c = self.pts[[0, 5, 9, 13, 17], :2].mean(axis=0)
        return np.array([c[0] / self.w, c[1] / self.h])


@dataclass
class HandState:
    """Sortie du module pour UNE main (coordonnees en pixels de l'image analysee)."""
    track_id: int
    gesture: str = UNKNOWN
    fingers: Tuple[bool, ...] = (False,) * 5     # pouce, index, majeur, annulaire, auriculaire
    n_fingers: int = 0
    confidence: float = 0.0                      # confiance MediaPipe de la main
    gesture_confidence: float = 0.0
    center: Tuple[float, float] = (0.0, 0.0)     # centre de la paume (filtre)
    index_tip: Tuple[float, float] = (0.0, 0.0)  # point de pointage (filtre)
    center_norm: Tuple[float, float] = (0.0, 0.0)     # 0..1
    index_tip_norm: Tuple[float, float] = (0.0, 0.0)  # 0..1
    finger_tips: Tuple = ()                      # 5 x (x, y) pixels, filtres (pouce..auriculaire)
    finger_tips_norm: Tuple = ()                 # 5 x (x, y) 0..1, filtres
    bbox: Tuple[int, int, int, int] = (0, 0, 0, 0)
    landmarks: Optional[np.ndarray] = None       # (21, 2) pixels, bruts
    pinch: float = 0.0
    predicted: bool = False                      # True = main perdue, derniere position gardee

    def to_dict(self):
        d = {k: v for k, v in self.__dict__.items() if k != "landmarks"}
        d["fingers"] = list(self.fingers)
        return d


class _Track:
    def __init__(self, tid, cfg):
        self.id, self.cfg = tid, cfg
        self.f_centre = PointFilter(cfg)
        self.f_tips = [PointFilter(cfg) for _ in BOUTS_DOIGTS]   # un filtre par bout de doigt
        self.stab = GestureStabilizer(cfg)
        self.hits, self.last_seen, self.matched = 0, 0.0, False
        self.det, self.centre_n, self.index_n, self.tips_n = None, None, None, None
        self.geste, self.geste_conf = UNKNOWN, 0.0

    def update(self, det, t):
        self.hits += 1
        self.last_seen, self.det, self.matched = t, det, True
        pts = det.pts
        self.centre_n = self.f_centre(det.centre_norm, t)
        self.tips_n = [f((pts[i, 0] / det.w, pts[i, 1] / det.h), t)
                       for f, i in zip(self.f_tips, BOUTS_DOIGTS)]
        self.index_n = self.tips_n[1]
        self.geste, self.geste_conf = self.stab.update(
            det.gesture.gesture, det.gesture.confidence, t)

    def etat(self):
        d = self.det
        w, h = d.w, d.h
        xy = d.pts[:, :2]
        x0, y0 = xy.min(axis=0)
        x1, y1 = xy.max(axis=0)
        return HandState(
            track_id=self.id, gesture=self.geste, fingers=d.gesture.fingers,
            n_fingers=d.gesture.count, confidence=float(d.score),
            gesture_confidence=float(self.geste_conf),
            center=(self.centre_n[0] * w, self.centre_n[1] * h),
            index_tip=(self.index_n[0] * w, self.index_n[1] * h),
            center_norm=tuple(self.centre_n), index_tip_norm=tuple(self.index_n),
            finger_tips=tuple((n[0] * w, n[1] * h) for n in self.tips_n),
            finger_tips_norm=tuple(tuple(n) for n in self.tips_n),
            bbox=(int(x0), int(y0), int(x1), int(y1)), landmarks=xy.copy(),
            pinch=d.gesture.pinch, predicted=not self.matched)


class TrackManager:
    def __init__(self, cfg):
        self.cfg, self.tracks, self.next_id = cfg, [], 1

    def update(self, detections, w, h, t):
        for tr in self.tracks:
            tr.matched = False
        paires = sorted(
            ((float(np.linalg.norm(tr.centre_n - d.centre_norm)), k, i)
             for k, tr in enumerate(self.tracks) for i, d in enumerate(detections)),
            key=lambda x: x[0])
        pris = set()
        for dist, k, i in paires:
            tr = self.tracks[k]
            if dist > self.cfg.match_dist or tr.matched or i in pris:
                continue
            tr.update(detections[i], t)
            pris.add(i)
        for i, d in enumerate(detections):
            if i not in pris:
                tr = _Track(self.next_id, self.cfg)
                self.next_id += 1
                tr.update(d, t)
                self.tracks.append(tr)
        self.tracks = [tr for tr in self.tracks if t - tr.last_seen <= self.cfg.lost_hold_s]
        etats = [tr.etat() for tr in self.tracks if tr.hits >= self.cfg.confirm_frames]
        return sorted(etats, key=lambda s: -s.confidence)