# ============================================================
# page_connexion.py : connexion de la camera IP Dahua (RTSP) ou d'une webcam
# ============================================================
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QLabel
import config
from interface.widgets import (Panneau, Puce, VideoLabel, entete, etiquette, bouton)

ETAPES = [
    "Connect the PC to the same network as the Dahua camera.",
    "Check the RTSP address (user, password, IP, subtype).",
    "Press Connect: the first image can take a few seconds.",
    "If the pointer lags, use the Sub stream (lower resolution).",
]

MESSAGES = {
    "connectee": "Video stream active.",
    "connexion": "Connecting...",
    "echec": "Connection failed. Check the network, the address and the password.",
    "deconnectee": "",
}


class PageConnexion(QWidget):
    parent_page = "reglages"

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.dernier_etat = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.puce_etape = Puce("Step 1 / 2", "info")      # visible seulement au demarrage
        tete = entete(app, "Camera", retour="reglages", droite=self.puce_etape)
        self.btn_retour = tete.btn_retour
        lay.addWidget(tete)

        corps = QHBoxLayout()
        corps.setSpacing(22)
        lay.addLayout(corps, 1)

        # ===== gauche : etapes =====
        guide = Panneau()
        guide.lay.addWidget(etiquette("Dahua IP camera", "h2"))
        guide.lay.addSpacing(4)
        for i, texte in enumerate(ETAPES):
            ligne = QHBoxLayout()
            ligne.setSpacing(14)
            num = QLabel(str(i + 1))
            num.setObjectName("num")
            num.setFixedSize(32, 32)
            num.setAlignment(Qt.AlignCenter)
            ligne.addWidget(num, 0, Qt.AlignTop)
            ligne.addWidget(etiquette(texte, None, wrap=True), 1)
            guide.lay.addLayout(ligne)
            guide.lay.addSpacing(6)
        guide.lay.addStretch()
        corps.addWidget(guide, 4)

        # ===== droite : formulaire + apercu =====
        droite = QVBoxLayout()
        droite.setSpacing(18)
        corps.addLayout(droite, 6)

        form = Panneau()
        form.lay.addWidget(etiquette("RTSP address", "muted"))
        self.champ_rtsp = QLineEdit(app.reglages.get("rtsp", config.RTSP_DEFAUT))
        self.champ_rtsp.setPlaceholderText(config.RTSP_DEFAUT)
        form.lay.addWidget(self.champ_rtsp)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addWidget(bouton("Connect", "or", self.connecter, ico="plug"))
        btns.addWidget(bouton("Disconnect", "sombre", self.deconnecter, ico="unplug"))
        btns.addWidget(bouton("Main stream", "bleu", lambda: self.choisir_flux(0)))
        btns.addWidget(bouton("Sub stream", "bleu", lambda: self.choisir_flux(1)))
        btns.addStretch()
        form.lay.addLayout(btns)

        # webcam (webcam du PC, ou telephone vu comme webcam avec Iriun / DroidCam)
        cam = QHBoxLayout()
        cam.setSpacing(10)
        cam.addWidget(etiquette("Webcam number", "muted"))
        self.champ_cam = QLineEdit(str(app.reglages.get("webcam", "0")))
        self.champ_cam.setFixedWidth(70)
        cam.addWidget(self.champ_cam)
        cam.addWidget(bouton("Use webcam", "bleu", self.webcam_pc, ico="monitor"))
        cam.addStretch()
        form.lay.addLayout(cam)
        self.message = etiquette("", "muted", wrap=True)
        form.lay.addWidget(self.message)
        droite.addWidget(form)

        self.video = VideoLabel("Preview", 360, 220)
        droite.addWidget(self.video, 1)

    # ---------------- actions ----------------
    def connecter(self):
        url = self.champ_rtsp.text().strip()
        if not url.lower().startswith("rtsp://"):
            self.message.setText("The address must start with rtsp://")
            return
        self.app.reglages["rtsp"] = url
        config.sauver_reglages(self.app.reglages)
        self.app.connecter_camera(url)          # puis calibrage automatique

    def choisir_flux(self, numero):
        """subtype=0 : flux principal, subtype=1 : sous-flux (puis reconnexion)."""
        url = self.champ_rtsp.text().strip()
        if "subtype=" in url:
            debut = url.index("subtype=") + len("subtype=")
            fin = debut
            while fin < len(url) and url[fin].isdigit():
                fin += 1
            url = url[:debut] + str(numero) + url[fin:]
            self.champ_rtsp.setText(url)
        self.connecter()

    def webcam_pc(self):
        numero = self.champ_cam.text().strip() or "0"
        if not numero.isdigit():
            self.message.setText("Webcam number must be 0, 1, 2...")
            return
        self.app.reglages["webcam"] = numero
        config.sauver_reglages(self.app.reglages)
        self.app.connecter_camera(numero)       # puis calibrage automatique

    def deconnecter(self):
        self.app.deconnecter_camera()

    def a_afficher(self):
        """Au demarrage : pas de bouton Back (on doit connecter la camera)."""
        self.btn_retour.setVisible(not self.app.demarrage)
        self.puce_etape.setVisible(self.app.demarrage)

    # ---------------- appelee par la boucle principale ----------------
    def maj(self):
        etat = self.app.camera.etat
        if etat != self.dernier_etat:
            self.dernier_etat = etat
            self.message.setText(MESSAGES[etat])
        if etat == "echec" and self.app.camera.erreur:
            self.message.setText(MESSAGES[etat] + "\n" + self.app.camera.erreur)
        self.video.afficher_frame(self.app.suiveur.image)