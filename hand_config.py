# ============================================================
# hand_config.py : tous les reglages du module main (un seul endroit)
# Modifier ici la resolution, le nombre de mains, les seuils...
# ============================================================
from dataclasses import dataclass


@dataclass
class HandConfig:
    # ---- detection (MediaPipe) ----
    max_hands: int = 1              # nombre maximal de mains suivies
    detection_conf: float = 0.6     # seuil de detection de la paume (monte = moins de faux positifs)
    presence_conf: float = 0.5
    tracking_conf: float = 0.5
    model_complexity: int = 1       # anciennes versions de mediapipe : 0 = rapide, 1 = precis
    process_width: int = 0          # 0 = resolution native ; sinon l'image est reduite a cette largeur

    # ---- validation anti-faux positifs ----
    min_score: float = 0.6          # confiance minimale de MediaPipe
    min_bbox_ratio: float = 0.0003  # surface min. de la main / surface image
    max_bbox_ratio: float = 0.60    # surface max.
    palm_ratio_range: tuple = (0.25, 3.0)   # largeur paume / longueur paume (coherence anatomique)
    confirm_frames: int = 2         # images consecutives pour confirmer une main
    lost_hold_s: float = 0.30       # on garde la main ce temps (s) apres sa disparition
    match_dist: float = 0.30        # distance max (image normalisee) pour associer 2 detections

    # ---- filtre de position (One Euro) : coordonnees normalisees 0..1 ----
    euro_min_cutoff: float = 1.2    # monte = plus reactif, plus de tremblement a l'arret
    euro_beta: float = 12.0         # monte = moins de retard quand la main bouge vite
    euro_dcutoff: float = 1.0

    # ---- gestes ----
    finger_straight_deg: float = 155.0   # angle de l'articulation >= : doigt tendu
    finger_bent_deg: float = 105.0       # angle <= : doigt replie
    thumb_open_ratio: float = 0.65       # distance(bout du pouce, base index) / taille paume
    min_gesture_conf: float = 0.45       # en dessous : UNKNOWN
    max_outside_ratio: float = 0.25      # part de points hors image au-dela de laquelle : UNKNOWN
    switch_frames: int = 3               # images consecutives pour changer de geste (anti-scintillement)
    gesture_hold_s: float = 0.40         # dernier geste fiable conserve ce temps (s)