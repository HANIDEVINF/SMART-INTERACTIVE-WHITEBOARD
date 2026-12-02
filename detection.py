"""detection.py - Detection de la MAIN uniquement, avec MediaPipe Hands (reconnait une vraie main :
le visage, le bras, le mur... ne sont JAMAIS detectes).
  image BGR -> MediaPipe Hands -> bout de l'index (landmark 8) = pointeur -> lissage temporel.
Le masque affiche dans le mini-ecran = enveloppe convexe des 21 points de la main.
Les fonctions NumPy (erode3, dilate3, largest_component...) restent utilisees par calibration.py.
"""
import os
import time
import urllib.request
import cv2
import numpy as np
import config as C

try:
    import mediapipe as mp
except ImportError:
    mp = None


def bgr_to_hsv(img):
    """BGR uint8 -> HSV float (H en degres [0,360), S et V dans [0,1])."""
    f = img.astype(np.float32) / 255.0
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    d = mx - mn
    safe = np.where(d > 1e-6, d, 1.0)
    h = np.select([mx == r, mx == g],
                  [((g - b) / safe) % 6, (b - r) / safe + 2],
                  default=(r - g) / safe + 4)
    h = np.where(d > 1e-6, h * 60.0, 0.0)
    s = np.where(mx > 1e-6, d / np.where(mx > 1e-6, mx, 1.0), 0.0)
    return np.stack([h, s, mx], axis=-1)


def erode3(mask):
    """Erosion 3x3 : un pixel reste a 1 si ses 8 voisins sont a 1."""
    h, w = mask.shape
    p = np.pad(mask, 1)
    out = mask.copy()
    for dy in range(3):
        for dx in range(3):
            out &= p[dy:dy + h, dx:dx + w]
    return out


def dilate3(mask):
    """Dilatation 3x3 : un pixel passe a 1 si un de ses voisins est a 1."""
    h, w = mask.shape
    p = np.pad(mask, 1)
    out = mask.copy()
    for dy in range(3):
        for dx in range(3):
            out |= p[dy:dy + h, dx:dx + w]
    return out


def hand_clean(mask):
    """Garde un pixel s'il a au moins 3 voisins actifs : enleve le bruit sans effacer une petite main lointaine."""
    h, w = mask.shape
    m = mask.astype(np.uint8)
    p = np.pad(m, 1)
    n = sum(p[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)) - m
    return mask & (n >= 3)


def load_params():
    """Toujours la main : marker.json est ignore."""
    return dict(C.DEFAULT_MARKER)


def save_params(p):
    """Plus de sauvegarde de couleur (mode main uniquement)."""
    pass


def largest_component(mask):
    """Plus grande composante connexe (4-voisinage, pile) -> tableau (n,2) de (y,x)."""
    h, w = mask.shape
    seen = np.zeros(mask.shape, bool)
    best = []
    for sy, sx in zip(*np.nonzero(mask)):
        if seen[sy, sx]:
            continue
        comp, stack = [], [(sy, sx)]
        seen[sy, sx] = True
        while stack:
            y, x = stack.pop()
            comp.append((y, x))
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        if len(comp) > len(best):
            best = comp
    return np.array(best)


def bgr_to_ycrcb(img):
    """BGR uint8 -> (Y, Cr, Cb) float (formules ITU-R 601)."""
    f = img.astype(np.float32)
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    return y, (r - y) * 0.713 + 128.0, (b - y) * 0.564 + 128.0


def polygon_mask(poly, h, w, stride):
    """Masque (h,w) des pixels (grille reduite par 'stride') situes dans un quadrilatere convexe."""
    ys, xs = np.mgrid[0:h, 0:w]
    px, py = xs * stride, ys * stride
    area = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly)))
    orient = 1.0 if area >= 0 else -1.0
    inside = np.ones((h, w), bool)
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % len(poly)]
        inside &= orient * ((x1 - x0) * (py - y0) - (y1 - y0) * (px - x0)) >= 0
    return inside


PRESETS = {"hand": dict(C.DEFAULT_MARKER)}


def sample_marker_params(frame, x, y):
    """Desactive : la detection de couleur n'est plus utilisee (retourne toujours le reglage main)."""
    return dict(C.DEFAULT_MARKER)


def sample_skin_params(frame, x, y):
    return dict(C.DEFAULT_MARKER)


class MarkerDetector:
    """Detecte la MAIN (MediaPipe). Meme interface qu'avant : detect(frame) -> (position image, masque)."""

    TIP = 8   # landmark 8 = bout de l'index

    def __init__(self, params=None):
        self.pos, self.lost = None, 0
        self.pinch = None                 # distance pouce-index / taille paume (None = pas de main)
        self.zone_poly = None
        self.params, self.mode = dict(C.DEFAULT_MARKER), "hand"
        self.hands, self.landmarker, self._t0 = None, None, time.time()
        if mp is None:
            print("mediapipe non installe : pip install mediapipe  (aucune main ne sera detectee)")
        elif hasattr(mp, "solutions"):                      # anciennes versions de mediapipe
            self.hands = mp.solutions.hands.Hands(
                static_image_mode=False, max_num_hands=1, model_complexity=0,
                min_detection_confidence=C.HAND_CONF, min_tracking_confidence=0.5)
        else:                                               # versions recentes : API "Tasks" + fichier modele
            self._init_tasks()

    def _init_tasks(self):
        try:
            if not os.path.exists(C.HAND_MODEL_FILE):
                print("Telechargement du modele de main (une seule fois, ~8 Mo)...")
                urllib.request.urlretrieve(C.HAND_MODEL_URL, C.HAND_MODEL_FILE)
            from mediapipe.tasks import python as mp_tasks
            from mediapipe.tasks.python import vision
            opts = vision.HandLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=C.HAND_MODEL_FILE),
                running_mode=vision.RunningMode.VIDEO, num_hands=1,
                min_hand_detection_confidence=C.HAND_CONF,
                min_hand_presence_confidence=0.5, min_tracking_confidence=0.5)
            self.landmarker = vision.HandLandmarker.create_from_options(opts)
        except Exception as e:
            print("Impossible de charger le detecteur de main :", e)
            print("-> telecharge a la main", C.HAND_MODEL_URL, "et mets-le a cote de main.py sous le nom",
                  C.HAND_MODEL_FILE)
            self.landmarker = None

    def set_params(self, p):
        self.pos, self.lost = None, 0

    def set_zone(self, poly):
        """Conserve pour compatibilite (la main est reconnue par forme, plus besoin de zone)."""
        self.zone_poly = poly

    def _find_hand(self, frame):
        """Retourne les 21 points (x, y) en pixels image, ou None."""
        h, w = frame.shape[:2]
        rgb = np.ascontiguousarray(frame[..., ::-1])
        if self.hands is not None:
            rgb.flags.writeable = False
            res = self.hands.process(rgb)
            lms = res.multi_hand_landmarks[0].landmark if res.multi_hand_landmarks else None
        elif self.landmarker is not None:
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts = int((time.time() - self._t0) * 1000)
            ts = max(ts, getattr(self, "_last_ts", -1) + 1)          # les horodatages doivent croitre
            self._last_ts = ts
            res = self.landmarker.detect_for_video(img, ts)
            lms = res.hand_landmarks[0] if res.hand_landmarks else None
        else:
            return None
        if lms is None:
            return None
        return np.array([[p.x * w, p.y * h] for p in lms], np.float32)

    def detect(self, frame):
        """Retourne (position image lissee ou None, masque reduit par DETECT_STRIDE)."""
        st = C.DETECT_STRIDE
        mask = np.zeros(((frame.shape[0] + st - 1) // st, (frame.shape[1] + st - 1) // st), np.uint8)
        pts = self._find_hand(frame)
        if pts is None:
            self.pinch = None
            self.lost += 1
            if self.lost > C.LOST_FRAMES:
                self.pos = None
            return (tuple(self.pos) if self.pos is not None else None), mask.astype(bool)
        self.lost = 0
        palm = max(float(np.linalg.norm(pts[0] - pts[9])), 1e-6)
        self.pinch = float(np.linalg.norm(pts[4] - pts[8])) / palm
        hull = cv2.convexHull((pts / st).astype(np.int32))
        cv2.fillConvexPoly(mask, hull, 1)
        p = pts[self.TIP].astype(float)
        if self.pos is None:
            self.pos = p
        else:
            dist = np.linalg.norm(p - self.pos)
            alpha = min(1.0, C.SMOOTH_ALPHA + dist / 100.0)
            self.pos = (1 - alpha) * self.pos + alpha * p
        return tuple(self.pos), mask.astype(bool)