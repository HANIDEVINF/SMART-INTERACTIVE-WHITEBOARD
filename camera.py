# ============================================================
# camera.py : connexion a la camera (camera IP Dahua en RTSP, ou webcam)
# La connexion se fait dans un thread : l'interface ne se bloque pas.
# Le thread lit en continu et ne garde que la DERNIERE image (pas de retard).
# ============================================================
import os
# Doit etre defini AVANT l'ouverture du flux : RTSP en TCP (pas d'images grises
# ni de paquets perdus) + latence minimale.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS",
                      "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay")
import threading
import time
import cv2
import config

DELAI_OUVERTURE_MS = 8000     # abandon si la camera ne repond pas (defaut OpenCV : 30 s)
DELAI_PERTE_FLUX = 10.0       # secondes sans image -> on tente de se reconnecter
LARGEUR_MAX = 1280            # les images plus grandes (1080p, 4K) sont reduites ici


class Camera:
    def __init__(self):
        self.frame = None
        self.numero = 0             # +1 a chaque nouvelle image (evite de retraiter la meme)
        self.etat = "deconnectee"   # deconnectee / connexion / connectee / echec
        self.erreur = ""            # detail affiche dans la page Camera
        self._id = 0                # numero de la connexion en cours

    def connecter(self, source):
        """Lance la connexion. 'source' = URL rtsp://... ou '0' (webcam PC)."""
        self.arreter()
        self.etat = "connexion"
        self.erreur = ""
        threading.Thread(target=self._travail, args=(source, self._id),
                         daemon=True).start()

    @staticmethod
    def _ouvrir(source, webcam):
        if webcam:
            api = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
            cap = cv2.VideoCapture(source, api)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        else:
            try:
                cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG,
                                       [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, DELAI_OUVERTURE_MS,
                                        cv2.CAP_PROP_READ_TIMEOUT_MSEC, DELAI_OUVERTURE_MS])
            except (TypeError, cv2.error):          # ancienne version d'OpenCV
                cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)         # une seule image en attente
        return cap

    def _travail(self, source, ident):
        if str(source).isdigit():
            source = int(source)
        webcam = isinstance(source, int)
        cap = self._ouvrir(source, webcam)
        if ident != self._id:
            cap.release()
            return
        if not cap.isOpened():
            cap.release()
            self.erreur = ("Cannot open the stream. Check that the PC is on the camera "
                           "network, and the IP, user and password.")
            self.etat = "echec"
            return

        derniere_ok = time.time()
        tentatives = 0
        while ident == self._id:                    # lecture continue
            ok, image = cap.read()
            if ok and image is not None:
                if image.shape[1] > LARGEUR_MAX:    # reduit les tres grandes images
                    h = int(image.shape[0] * LARGEUR_MAX / image.shape[1])
                    image = cv2.resize(image, (LARGEUR_MAX, h), interpolation=cv2.INTER_AREA)
                if ident != self._id:
                    break
                self.frame = image
                self.numero += 1
                self.etat = "connectee"
                derniere_ok = time.time()
                tentatives = 0
                continue
            time.sleep(0.02)
            if time.time() - derniere_ok > (2.0 if webcam else DELAI_PERTE_FLUX):
                cap.release()
                if webcam or tentatives >= 3:       # on abandonne
                    self.erreur = "Video stream lost."
                    self.etat = "echec"
                    return
                tentatives += 1                     # flux RTSP perdu : on se reconnecte
                self.etat = "connexion"
                cap = self._ouvrir(source, webcam)
                derniere_ok = time.time()
        cap.release()

    def lire(self):
        """Derniere image recue (ou None)."""
        if self.frame is None:
            return None
        return self.frame.copy()

    def arreter(self):
        self._id += 1                        # arrete le thread en cours
        self.frame = None
        self.etat = "deconnectee"
        self.erreur = ""

    def est_connectee(self):
        return self.etat == "connectee"


def preparer(frame):
    """Reduit l'image a une largeur fixe (calculs plus rapides)."""
    h, w = frame.shape[:2]
    nouvelle_h = int(h * config.LARGEUR_VIDEO / w)
    return cv2.resize(frame, (config.LARGEUR_VIDEO, nouvelle_h))