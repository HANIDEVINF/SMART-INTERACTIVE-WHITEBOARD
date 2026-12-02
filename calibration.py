"""calibration.py - Calibration (fonctions pures, sans interface ; l'interface est dans screens_camera.py).

Deux methodes, au choix de l'utilisateur :
  - manuelle    : on clique les 4 coins dans l'image camera -> homographie (DLT/SVD, mapping.py)
  - automatique : l'ecran projete clignote noir puis blanc ; la difference des deux images donne la
                  zone projetee, dont on extrait les 4 coins -> meme homographie.
Dans les deux cas H envoie un point de l'image camera vers le repere tableau (pixels de l'interface).
"""
import json
import os
import numpy as np
import config as C
from mapping import BoardMapper, is_convex_quad, quad_area
from detection import erode3, dilate3, largest_component

M = 40  # marge des croix de calibration manuelle
PATTERN_PTS = np.array([[M, M], [C.UI_W - M, M], [C.UI_W - M, C.UI_H - M], [M, C.UI_H - M]], float)
CHECK_PTS = np.array([[C.UI_W / 2, M], [C.UI_W - M, C.UI_H / 2],
                      [C.UI_W / 2, C.UI_H - M], [M, C.UI_H / 2]], float)   # points de controle
BOARD_CORNERS = np.array([[0, 0], [C.UI_W, 0], [C.UI_W, C.UI_H], [0, C.UI_H]], float)


def save_calibration(corners_img, H, cam_key="", mode="manual", frame_area=None):
    with open(C.CALIB_FILE, "w") as f:
        json.dump({"corners_img": np.asarray(corners_img).tolist(), "H": np.asarray(H).tolist(),
                   "camera": cam_key, "mode": mode, "frame_area": frame_area}, f, indent=2)


def calibration_is_valid(corners_img, frame_area=None):
    """Quadrilatere convexe et assez grand : sinon l'homographie est degeneree (pointeur qui 'saute')."""
    frame_area = frame_area or C.CAM_W * C.CAM_H
    return is_convex_quad(corners_img) and quad_area(corners_img) >= C.MIN_QUAD_FRAC * frame_area


def load_mapper(cam_key=None):
    """Charge calibration.json ; None s'il manque, est invalide ou vient d'une autre camera."""
    if not os.path.exists(C.CALIB_FILE):
        return None
    try:
        with open(C.CALIB_FILE) as f:
            d = json.load(f)
        corners, H = d["corners_img"], np.array(d["H"], float)
        mapper = BoardMapper(H)
    except (OSError, ValueError, KeyError, np.linalg.LinAlgError):
        print("calibration.json illisible -> recalibration")
        return None
    if cam_key and d.get("camera") and d["camera"] != cam_key:
        print("calibration faite avec une autre camera -> recalibration")
        return None
    if not calibration_is_valid(corners, d.get("frame_area")):
        print("calibration.json invalide (tableau trop petit / mal clique) -> recalibration")
        return None
    mapper.mode = d.get("mode", "manual")
    return mapper


# ---------------------------------------------------------------- detection automatique
def otsu_threshold(img_u8):
    """Seuil d'Otsu : maximise la variance inter-classes de l'histogramme (0..255)."""
    hist = np.bincount(img_u8.ravel(), minlength=256).astype(float)
    levels = np.arange(256)
    w0 = np.cumsum(hist)
    w1 = hist.sum() - w0
    s0 = np.cumsum(hist * levels)
    with np.errstate(divide="ignore", invalid="ignore"):
        m0 = s0 / w0
        m1 = (s0[-1] - s0) / w1
        between = np.nan_to_num(w0 * w1 * (m0 - m1) ** 2)
    return int(np.argmax(between))


def detect_board_corners(dark, bright, stride=4):
    """dark / bright : images BGR (moyennes) de l'ecran projete noir puis blanc.
    Retourne (coins [HG, HD, BD, BG] en pixels image, message d'erreur ou "")."""
    g0 = dark.astype(np.float32).mean(axis=2)
    g1 = bright.astype(np.float32).mean(axis=2)
    diff = np.clip(g1 - g0, 0, 255)                          # ce qui s'est allume = la zone projetee
    if np.percentile(diff, 99) < 15:
        return None, "The camera does not see the screen light: point it at the projected screen"
    h, w = diff.shape
    hh, ww = h // stride, w // stride
    small = diff[:hh * stride, :ww * stride].reshape(hh, stride, ww, stride).mean(axis=(1, 3))
    thr = max(otsu_threshold(np.clip(small, 0, 255).astype(np.uint8)), 12)
    mask = dilate3(erode3(small > thr))                       # ouverture : supprime le bruit
    comp = largest_component(mask)
    if len(comp) < 30:
        return None, "No bright area found: is the projected screen visible?"
    px, py = (comp[:, 1] + 0.5) * stride, (comp[:, 0] + 0.5) * stride
    s, d = px + py, px - py                                    # coins = points extremes de la zone
    idx = (np.argmin(s), np.argmax(d), np.argmax(s), np.argmin(d))   # HG, HD, BD, BG
    corners = np.array([[px[i], py[i]] for i in idx], float)
    centre = np.array([px.mean(), py.mean()])
    v = corners - centre                                       # recule d'un demi-bloc (bord reel)
    corners = corners + v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6) * stride * 0.6
    return corners, ""