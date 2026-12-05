# ============================================================
# hand_gestures.py : validation d'une main + reconnaissance du geste
# Entree : 21 points (x, y, z) EN PIXELS. Aucune dependance a MediaPipe.
# Les angles et distances relatives ne dependent ni de l'orientation
# de la main ni de sa taille (donc de la distance a la camera).
# ============================================================
from dataclasses import dataclass
import numpy as np

OPEN, CLOSED, PARTIAL, POINTING, UNKNOWN = "OPEN", "CLOSED", "PARTIAL", "POINTING", "UNKNOWN"
GESTES = (OPEN, CLOSED, PARTIAL, POINTING, UNKNOWN)
NOMS_DOIGTS = ("thumb", "index", "middle", "ring", "pinky")

# (base MCP, articulation PIP, bout) des 4 doigts longs (numerotation MediaPipe)
_DOIGTS = ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))


def _dist(p, a, b):
    return float(np.linalg.norm(p[a] - p[b]))


def _angle(p, a, b, c):
    """Angle (degres) au point b entre les segments b->a et b->c. 180 = tendu."""
    v1, v2 = p[a] - p[b], p[c] - p[b]
    n = np.linalg.norm(v1) * np.linalg.norm(v2)
    if n < 1e-9:
        return 0.0
    return float(np.degrees(np.arccos(np.clip(np.dot(v1, v2) / n, -1.0, 1.0))))


def taille_paume(p):
    """Echelle de la main (moyenne poignet -> bases index/majeur/annulaire)."""
    return max((_dist(p, 0, 5) + _dist(p, 0, 9) + _dist(p, 0, 13)) / 3.0, 1e-6)


def _score_angle(angle, cfg):
    """Angle -> score continu dans [-1, 1] : +1 = tendu, -1 = replie, ~0 = ambigu."""
    milieu = (cfg.finger_straight_deg + cfg.finger_bent_deg) / 2
    demi = (cfg.finger_straight_deg - cfg.finger_bent_deg) / 2
    return float(np.clip((angle - milieu) / demi, -1.0, 1.0))


def scores_doigts(p, cfg):
    """Score de chaque doigt (pouce, index, majeur, annulaire, auriculaire) : >0 = tendu."""
    paume = taille_paume(p)
    scores = []
    # pouce : ecart bout-du-pouce / base de l'index (replie sur la paume = proche)
    s_ecart = float(np.clip((_dist(p, 4, 5) / paume - cfg.thumb_open_ratio) / 0.25, -1, 1))
    s_angle = _score_angle(_angle(p, 2, 3, 4), cfg)
    scores.append(min(s_ecart, s_angle))
    # 4 doigts longs : angle a l'articulation PIP + le bout doit etre plus loin du poignet que le PIP
    for mcp, pip, tip in _DOIGTS:
        s = _score_angle(_angle(p, mcp, pip, tip), cfg)
        if _dist(p, tip, 0) < _dist(p, pip, 0):
            s = min(s, -0.3)
        scores.append(s)
    return np.array(scores, np.float32)


def est_main_plausible(p, score, w, h, cfg):
    """Rejette ce qui ne ressemble pas a une main (confiance, taille, proportions)."""
    if score < cfg.min_score:
        return False
    x0, y0 = p[:, :2].min(axis=0)
    x1, y1 = p[:, :2].max(axis=0)
    ratio = (x1 - x0) * (y1 - y0) / float(w * h)
    if not (cfg.min_bbox_ratio <= ratio <= cfg.max_bbox_ratio):
        return False
    longueur = _dist(p, 0, 9)
    if longueur < 1e-6:
        return False
    bas, haut = cfg.palm_ratio_range
    return bas <= _dist(p, 5, 17) / longueur <= haut


@dataclass
class GestureResult:
    gesture: str
    fingers: tuple          # (pouce, index, majeur, annulaire, auriculaire) -> True = tendu
    count: int
    confidence: float       # 0..1
    pinch: float            # distance pouce-index / taille paume
    scores: np.ndarray


def classifier(p, hand_score, outside_ratio, cfg):
    """Retourne le geste brut (image par image). La stabilisation est faite ailleurs."""
    scores = scores_doigts(p, cfg)
    ext = tuple(bool(s > 0) for s in scores)
    count = sum(ext)
    certitude = float(np.mean(np.abs(scores)))
    visibilite = max(0.0, 1.0 - 2.0 * outside_ratio)
    conf = float(hand_score) * visibilite * certitude
    pinch = _dist(p, 4, 8) / taille_paume(p)

    if outside_ratio > cfg.max_outside_ratio or conf < cfg.min_gesture_conf:
        geste = UNKNOWN
    elif count == 5:
        geste = OPEN
    elif count == 0:
        geste = CLOSED
    elif ext[1] and not any(ext[2:]):          # index tendu, majeur/annulaire/auriculaire replies
        geste = POINTING
    else:
        geste = PARTIAL
    return GestureResult(geste, ext, count, conf, pinch, scores)