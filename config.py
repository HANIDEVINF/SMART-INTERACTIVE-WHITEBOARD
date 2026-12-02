"""config.py - Constantes globales du projet (tout ce qu'on peut regler est ici)."""

# ---- Interface projetee (= systeme de coordonnees "tableau", en pixels) ----
UI_W, UI_H = 1280, 720

# ---- Camera ----
CAMERA_INDEX = 0
CAM_W, CAM_H = 640, 480

# ---- Fichiers de configuration generes par l'application ----
CALIB_FILE = "calibration.json"   # homographie image -> tableau
MARKER_FILE = "marker.json"       # (ignore : detection de la main uniquement)
KEYMAP_FILE = "keymap.json"       # codes des touches de la telecommande
CAMERA_FILE = "camera.json"       # source camera choisie (PC / USB / telephone)
IMAGES_DIR = "images"

# ---- Detection de la MAIN (peau, espace YCrCb + filtres) ----
DETECT_STRIDE = 2        # on traite 1 pixel sur 2 (vitesse)
DEFAULT_MARKER = {"mode": "hand", "cr_min": 135.0, "cr_max": 170.0,
                  "cb_min": 80.0, "cb_max": 125.0, "y_min": 50.0}
MIN_HAND_AREA = 40
HAND_MODEL_FILE = "hand_landmarker.task"   # modele telecharge automatiquement (mediapipe recent)
HAND_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
                  "hand_landmarker/float16/latest/hand_landmarker.task")
HAND_CONF = 0.6          # confiance MediaPipe (0..1) : monte = moins de faux positifs
HAND_TIP_FRAC = 0.02
MIN_AREA = 6             # nb min de pixels (image reduite) : main lointaine
ROBUST_RADIUS = 30       # rayon (image reduite) pour rejeter les parasites
SMOOTH_ALPHA = 0.45      # lissage exponentiel (0..1, grand = reactif)
LOST_FRAMES = 8          # nb d'images pendant lesquelles on garde la derniere position
BOARD_MARGIN = 40        # tolerance hors du tableau (pixels tableau)
MIN_QUAD_FRAC = 0.04     # le tableau doit occuper >= 4 % de l'image camera

# ---- Calibration automatique (l'ecran projete clignote noir puis blanc) ----
AUTO_SETTLE = 1.0
AUTO_CAPTURE = 0.6

# ---- Telecommande ----
REMOTE_BACKEND = "auto"
CLICK_DEBOUNCE = 0.25
DEFAULT_KEYMAP = {
    "left_codes":  [2228224, 65366, 2555904, 65363, ord('n')],
    "right_codes": [2162688, 65365, 2424832, 65361, ord('p')],
    "left_names":  ["page_down", "right", "down", "n"],
    "right_names": ["page_up", "left", "up", "p"],
}

# ---- Gestes de la main (zoom et changement de page) ----
PINCH_ON = 0.30          # pouce-index : distance / taille de la paume ; < PINCH_ON = pince fermee
PINCH_OFF = 0.45         # > PINCH_OFF = pince relachee (hysteresis)
PINCH_STEP = 50          # pixels tableau parcourus (haut/bas) pour un cran de zoom
SWIPE_DIST = 380         # glissement horizontal minimal (pixels tableau)
SWIPE_WINDOW = 0.6       # ... effectue en moins de ce temps (s)
SWIPE_COOLDOWN = 1.2     # pause apres un balayage (evite le "retour" de la main)

# ---- Clic par maintien de la main (dwell) ----
DWELL_TIME = 1.2
DWELL_RADIUS = 28

# ---- Palette victorienne "rose & or" (BGR) ----
BG_TOP = (46, 22, 74)
BG_BOTTOM = (28, 10, 30)
BG = BG_BOTTOM
HEADER_TOP, HEADER_BOTTOM = (66, 38, 110), (44, 22, 66)
PANEL = (48, 28, 66)
HOVER = (76, 48, 104)
GOLD = (90, 172, 212)
GOLD_LIGHT = (150, 221, 245)
GOLD_DARK = (48, 104, 140)
IVORY = (216, 238, 248)
ACCENT = GOLD
TEXT = IVORY
GRAY = (176, 180, 204)
POINTER_COLOR = (40, 170, 255)
CLICK_LEFT = GOLD_LIGHT
CLICK_RIGHT = (170, 140, 232)
DANGER = (70, 36, 140)
CARD_COLORS = [(116, 92, 176), (156, 88, 122), (124, 108, 44), (52, 120, 168)]
PEN_COLORS = [IVORY, GOLD_LIGHT, (170, 140, 232), (232, 170, 196), (232, 210, 150)]
PEN_SIZES = [4, 10, 22]