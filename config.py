# ============================================================
# config.py : reglages generaux du projet
# ============================================================
import json
import os

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER_REGLAGES = os.path.join(DOSSIER, "reglages.json")

# Camera IP Dahua (flux RTSP)
#   subtype=0 -> flux principal (haute resolution, plus de retard)
#   subtype=1 -> sous-flux (basse resolution, plus rapide pour la detection)
RTSP_DEFAUT = "rtsp://admin:admin@10.0.211.200:554/cam/realmonitor?channel=1&subtype=1"

# Detection de la main (MediaPipe)
# Avec les versions recentes de mediapipe, le modele est telecharge automatiquement
# (une seule fois, ~8 Mo) dans le dossier du projet.
HAND_MODEL_FILE = os.path.join(DOSSIER, "hand_landmarker.task")
HAND_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
                  "hand_landmarker/float16/latest/hand_landmarker.task")
HAND_CONF = 0.6      # confiance MediaPipe (0..1) : monte = moins de faux positifs

# Largeur de l'image traitee (la hauteur suit le format de la camera)
LARGEUR_VIDEO = 640

# Taille du tableau dans son propre repere (unites arbitraires)
TAB_L, TAB_H = 1000, 600

# Reglages par defaut (sauvegardes dans reglages.json)
# 16777239 = Page Down ("Next")   -> clic gauche
# 16777238 = Page Up   ("Previous") -> clic droit
REGLAGES_DEFAUT = {
    "rtsp": RTSP_DEFAUT,           # flux de la camera IP Dahua
    "webcam": "0",
    "peau": None,                  # couleur de peau apprise [bas, haut]
    "touche_clic_gauche": 16777239,
    "touche_clic_droit": 16777238,
    "dwell_s": 1.0,                # duree de maintien pour un clic avec la main (s)
    "dwell_actif": True,           # clic par maintien actif
    "miroir": True,                # apercu en miroir (retournement horizontal de la camera)
}


def charger_reglages():
    reglages = dict(REGLAGES_DEFAUT)
    try:
        with open(FICHIER_REGLAGES, "r", encoding="utf-8") as f:
            reglages.update(json.load(f))
    except (OSError, ValueError):
        pass
    return reglages


def sauver_reglages(reglages):
    try:
        with open(FICHIER_REGLAGES, "w", encoding="utf-8") as f:
            json.dump(reglages, f, indent=2)
    except OSError:
        pass