# ============================================================
# hand_detection.py : detection de la MAIN (MediaPipe) + suivi + gestes
#
#   image BGR -> MediaPipe Hand Landmarker (21 points anatomiques)
#             -> validation (anti-visage / anti-objet)
#             -> classification du geste (hand_gestures.py)
#             -> suivi + filtrage (hand_tracking.py)
#             -> liste de HandState
#
# Deux facons de l'utiliser :
#   1) HandTracker  : interface complete (plusieurs mains, gestes, confiance...)
#   2) DetecteurMain: MEME interface qu'avant (detecter -> (pointeur, contour)),
#                     donc tracker.py et l'interface n'ont pas besoin de changer.
# ============================================================
import os
import time
import urllib.request
import cv2
import numpy as np
import config
from hand_config import HandConfig
from hand_gestures import est_main_plausible, classifier
from hand_tracking import TrackManager, Detection

try:
    import mediapipe as mp
except ImportError:
    mp = None

BOUT_INDEX = 8
HAND_CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
                    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
                    (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]

# Valeurs gardees pour compatibilite (la couleur de peau n'est plus utilisee)
BAS_DEFAUT = (20, 133, 77)
HAUT_DEFAUT = (255, 173, 127)


# ------------------------------------------------------------
# Acces a MediaPipe (ancienne API "solutions" ou nouvelle API "Tasks")
# ------------------------------------------------------------
class MediaPipeBackend:
    """detect(image BGR) -> liste de (landmarks (21,3) normalises 0..1, score)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.hands = self.landmarker = None
        self._t0, self._dernier_ts = time.time(), -1
        if mp is None:
            print("mediapipe non installe : pip install mediapipe")
        elif hasattr(mp, "solutions"):
            self.hands = mp.solutions.hands.Hands(
                static_image_mode=False, max_num_hands=cfg.max_hands,
                model_complexity=cfg.model_complexity,
                min_detection_confidence=cfg.detection_conf,
                min_tracking_confidence=cfg.tracking_conf)
        else:
            self._init_tasks()

    @property
    def disponible(self):
        return self.hands is not None or self.landmarker is not None

    def _init_tasks(self):
        try:
            if not os.path.exists(config.HAND_MODEL_FILE):
                print("Telechargement du modele de main (une seule fois, ~8 Mo)...")
                urllib.request.urlretrieve(config.HAND_MODEL_URL, config.HAND_MODEL_FILE)
            from mediapipe.tasks import python as mp_tasks
            from mediapipe.tasks.python import vision
            opts = vision.HandLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=config.HAND_MODEL_FILE),
                running_mode=vision.RunningMode.VIDEO, num_hands=self.cfg.max_hands,
                min_hand_detection_confidence=self.cfg.detection_conf,
                min_hand_presence_confidence=self.cfg.presence_conf,
                min_tracking_confidence=self.cfg.tracking_conf)
            self.landmarker = vision.HandLandmarker.create_from_options(opts)
        except Exception as e:
            print("Impossible de charger le detecteur de main :", e)
            print("-> telecharge a la main", config.HAND_MODEL_URL, "et mets-le dans le dossier"
                  " du projet sous le nom", os.path.basename(config.HAND_MODEL_FILE))

    @staticmethod
    def _en_tableau(lms):
        return np.array([[p.x, p.y, p.z] for p in lms], np.float32)

    def detect(self, bgr):
        rgb = np.ascontiguousarray(bgr[..., ::-1])
        if self.hands is not None:
            rgb.flags.writeable = False
            res = self.hands.process(rgb)
            if not res.multi_hand_landmarks:
                return []
            return [(self._en_tableau(m.landmark), float(c.classification[0].score))
                    for m, c in zip(res.multi_hand_landmarks, res.multi_handedness)]
        if self.landmarker is not None:
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts = max(int((time.time() - self._t0) * 1000), self._dernier_ts + 1)  # doit croitre
            self._dernier_ts = ts
            res = self.landmarker.detect_for_video(img, ts)
            return [(self._en_tableau(m), float(c[0].score))
                    for m, c in zip(res.hand_landmarks, res.handedness)]
        return []


# ------------------------------------------------------------
# Interface complete
# ------------------------------------------------------------
class HandTracker:
    """process(image BGR) -> liste de HandState (la meilleure main en premier)."""

    def __init__(self, cfg=None):
        self.cfg = cfg or HandConfig()
        self.backend = MediaPipeBackend(self.cfg)
        self.manager = TrackManager(self.cfg)
        self.latency_ms = 0.0
        self._t0 = time.perf_counter()

    @property
    def disponible(self):
        return self.backend.disponible

    def reset(self):
        self.manager = TrackManager(self.cfg)

    def _reduire(self, frame):
        h, w = frame.shape[:2]
        if self.cfg.process_width and w > self.cfg.process_width:
            return cv2.resize(frame, (self.cfg.process_width, int(h * self.cfg.process_width / w)),
                              interpolation=cv2.INTER_AREA)
        return frame

    def process(self, frame):
        debut = time.perf_counter()
        h, w = frame.shape[:2]
        dets = []
        for lm, score in self.backend.detect(self._reduire(frame)):
            pts = lm * np.array([w, h, w], np.float32)         # pixels (z a la meme echelle que x)
            if not est_main_plausible(pts, score, w, h, self.cfg):
                continue
            dehors = float(np.mean((lm[:, 0] < 0) | (lm[:, 0] > 1) | (lm[:, 1] < 0) | (lm[:, 1] > 1)))
            dets.append(Detection(pts, score, classifier(pts, score, dehors, self.cfg), dehors, w, h))
        etats = self.manager.update(dets, w, h, debut - self._t0)
        self.latency_ms = (time.perf_counter() - debut) * 1000.0
        return etats


# ------------------------------------------------------------
# Compatibilite avec le projet existant (tracker.py, page_calibration.py)
# ------------------------------------------------------------
class DetecteurMain:
    def __init__(self):
        self.suivi = HandTracker(HandConfig(max_hands=1, detection_conf=config.HAND_CONF))
        self.bas = np.array(BAS_DEFAUT, np.uint8)
        self.haut = np.array(HAUT_DEFAUT, np.uint8)
        self.masque = None
        self.points = None            # 21 points (pixels)
        self.doigts = None            # (pouce, index, majeur, annulaire, auriculaire) tendus ?
        self.pince = None             # distance pouce-index / taille de la paume
        self.bouts = None             # 5 bouts de doigts filtres (pixels) : pouce..auriculaire
        self.etat = None              # dernier HandState complet (geste, confiance...)

    # anciens reglages de couleur (sans effet avec MediaPipe)
    def definir(self, bas, haut):
        self.bas, self.haut = np.array(bas, np.uint8), np.array(haut, np.uint8)

    def lire(self):
        return [int(v) for v in self.bas], [int(v) for v in self.haut]

    def par_defaut(self):
        self.definir(BAS_DEFAUT, HAUT_DEFAUT)

    def apprendre(self, frame, zone):
        return self.lire()

    def detecter(self, frame):
        """Retourne (pointeur (x, y) en pixels, contour de la main) ou (None, None)."""
        h, w = frame.shape[:2]
        self.masque = np.zeros((h, w), np.uint8)
        etats = self.suivi.process(frame)
        if not etats:
            self.etat = self.points = self.doigts = self.pince = self.bouts = None
            return None, None
        s = etats[0]
        self.etat, self.points = s, s.landmarks
        self.doigts, self.pince = s.fingers, s.pinch
        self.bouts = s.finger_tips
        contour = cv2.convexHull(s.landmarks.astype(np.int32))
        cv2.fillConvexPoly(self.masque, contour, 255)
        return (int(s.index_tip[0]), int(s.index_tip[1])), contour


def dessiner_main(frame, pointeur, contour):
    cv2.drawContours(frame, [contour], -1, (200, 150, 255), 2)
    cv2.circle(frame, pointeur, 13, (255, 255, 255), -1)
    cv2.circle(frame, pointeur, 13, (150, 120, 255), 4)