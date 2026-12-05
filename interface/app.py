# ============================================================
# app.py : fenetre principale
#  - pages empilees (une par fichier)
#  - boucle camera : suit la main et deplace le reticule
#  - telecommande : Next = clic gauche, Previous = clic droit
#  - clic par maintien (dwell) : la main reste sur un bouton -> clic gauche
#  - demarrage : Camera -> Calibration -> Accueil
# ============================================================
import math
import time
from PySide6.QtCore import Qt, QEvent, QTimer, QPoint
from PySide6.QtGui import QCursor, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QMainWindow, QStackedWidget, QApplication,
                               QVBoxLayout, QHBoxLayout, QLineEdit)
import config
from camera import Camera
from tracker import Suiveur
from remote import Telecommande
from dwell import DwellClicker
from interface.widgets import FondTheme, Pilule, etiquette, cible_dwell
from interface.reticule import Reticule
from interface.page_accueil import PageAccueil
from interface.page_dessin import PageDessin
from interface.page_image import PageImage
from interface.page_cours import PageCours
from interface.page_reglages import PageReglages
from interface.page_connexion import PageConnexion
from interface.page_calibration import PageCalibration
from interface.page_telecommande import PageTelecommande

ECART_REARMEMENT = 60      # px : apres un clic, la main doit bouger de cette distance avant un nouveau clic


class FenetrePrincipale(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Smart Whiteboard")
        self.resize(1280, 800)
        self.setMinimumSize(1100, 700)

        # ----- donnees partagees entre les pages -----
        self.camera = Camera()
        self.suiveur = Suiveur()
        self.reglages = config.charger_reglages()
        self.telecommande = Telecommande(self.reglages)
        self.suiveur.miroir = bool(self.reglages.get("miroir", True))   # effet miroir de la camera
        if self.reglages.get("peau"):           # couleur de peau apprise
            self.suiveur.detecteur.definir(*self.reglages["peau"])
        self.pointeur = None            # position du pointeur (QPoint, repere de la fenetre)
        self.cible_survol = None
        self._num_traite = -1           # derniere image de la camera deja analysee

        # ----- demarrage : Camera -> Calibration -> Accueil -----
        self.demarrage = True           # True tant que le premier calibrage n'est pas fait
        self.source_camera = None       # camera choisie (URL RTSP ou numero de webcam)
        self.source_calibree = None     # camera pour laquelle le calibrage est valide
        self.connexion_en_cours = False

        # ----- clic par maintien (dwell) -----
        self.dwell = DwellClicker(float(self.reglages.get("dwell_s", 1.0)))
        self._pos_clic = None           # position du dernier clic par maintien

        # ----- fond + pages + pilules du bas -----
        self.conteneur = FondTheme()
        self.setCentralWidget(self.conteneur)
        lay = QVBoxLayout(self.conteneur)
        lay.setContentsMargins(48, 34, 48, 20)
        lay.setSpacing(8)

        self.pile = QStackedWidget()
        lay.addWidget(self.pile, 1)
        self.info_touche = etiquette("", "muted", align=Qt.AlignHCenter)   # derniere touche recue
        lay.addWidget(self.info_touche)
        self.pages = {
            "accueil": PageAccueil(self),
            "dessin": PageDessin(self),
            "images": PageImage(self),
            "cours": PageCours(self),
            "reglages": PageReglages(self),
            "camera": PageConnexion(self),
            "calibration": PageCalibration(self),
            "telecommande": PageTelecommande(self),
        }
        for page in self.pages.values():
            self.pile.addWidget(page)

        pilules = QHBoxLayout()
        pilules.setSpacing(34)
        pilules.addStretch()
        pilules.addWidget(Pilule("NEXT: left click", "or"))
        pilules.addWidget(Pilule("PREVIOUS: right click", "rose"))
        pilules.addStretch()
        lay.addLayout(pilules)

        # ----- reticule (la cible), au-dessus de tout -----
        self.reticule = Reticule(self.conteneur)
        self.conteneur.plein_cadre.append(self.reticule)
        self.reticule.setGeometry(self.conteneur.rect())
        self.reticule.raise_()

        # ----- boucle principale (environ 33 images / seconde) -----
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(30)

        QApplication.instance().installEventFilter(self)
        self.afficher("camera")         # 1re page : choix / connexion de la camera

    # ------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------
    def afficher(self, nom):
        page = self.pages[nom]
        self.pile.setCurrentWidget(page)
        if hasattr(page, "a_afficher"):          # la page se prepare (ex. bouton Back)
            page.a_afficher()
        self.dwell.reset()
        self.reticule.definir_progression(0.0)
        self.reticule.raise_()

    def retour(self):
        """Revient a la page parente (accueil par defaut)."""
        page = self.pile.currentWidget()
        if page is self.pages["accueil"]:
            return
        if self.demarrage and page in (self.pages["camera"], self.pages["calibration"]):
            return                               # on ne quitte pas le demarrage a moitie
        self.afficher(getattr(page, "parent_page", "accueil"))

    # ------------------------------------------------------------
    # Camera et calibrage (appeles par les pages Camera / Calibration / Settings)
    # ------------------------------------------------------------
    def connecter_camera(self, source):
        """Lance la connexion ; quand elle reussit, tick() passe au calibrage."""
        self.source_camera = str(source)
        self.connexion_en_cours = True
        self.camera.connecter(source)

    def deconnecter_camera(self):
        self.connexion_en_cours = False
        self.camera.arreter()

    def effacer_calibration(self):
        """Efface le calibrage (tableau + interface de la page Calibration)."""
        self.pages["calibration"].reset()
        self.source_calibree = None

    def camera_connectee(self):
        """Nouvelle camera connectee : l'ancien calibrage n'est plus valable -> calibrage."""
        a_calibrer = (not self.suiveur.est_calibre()) or self.source_camera != self.source_calibree
        if a_calibrer:
            self.effacer_calibration()
        if self.pile.currentWidget() is self.pages["camera"]:
            self.afficher("calibration" if a_calibrer else "reglages")

    def calibration_validee(self):
        """Calibrage valide : accueil au premier demarrage, sinon retour aux reglages."""
        self.source_calibree = self.source_camera
        if self.demarrage:
            self.demarrage = False
            self.afficher("accueil")
        else:
            self.afficher("reglages")

    # ------------------------------------------------------------
    # Boucle principale : camera -> main -> reticule -> clic par maintien
    # ------------------------------------------------------------
    def tick(self):
        page = self.pile.currentWidget()

        if self.connexion_en_cours:                     # surveille la connexion demandee
            etat = self.camera.etat
            if etat == "connectee":
                self.connexion_en_cours = False
                self.camera_connectee()
                page = self.pile.currentWidget()
            elif etat == "echec":
                self.connexion_en_cours = False

        if self.camera.frame is None:
            self.suiveur.vider()
        elif self.camera.numero != self._num_traite:     # on n'analyse que les NOUVELLES images
            self._num_traite = self.camera.numero
            frame = self.camera.lire()
            if frame is not None:
                self.suiveur.traiter(frame, getattr(page, "besoin_cadre", False))

        # le pointeur suit la main (sans camera : il suit la souris, pour tester)
        W, H = self.conteneur.width(), self.conteneur.height()
        pos = None
        main = False
        n = self.suiveur.pointeur_norm
        if n is not None:
            pos = QPoint(int(n[0] * W), int(n[1] * H))
            main = True
        elif not self.camera.est_connectee():       # sans camera : le pointeur suit la souris
            p = self.conteneur.mapFromGlobal(QCursor.pos())
            if self.conteneur.rect().contains(p):
                pos = p
        self.pointeur = pos
        self.reticule.definir(pos)
        self.maj_survol(pos)
        self.maj_dwell(pos if main else None)           # clic par maintien : main seulement

        if hasattr(page, "maj"):
            page.maj()

    def maj_survol(self, pos):
        """Met en valeur la tuile qui se trouve sous le reticule."""
        cible = None
        if pos is not None:
            cible = QApplication.widgetAt(self.conteneur.mapToGlobal(pos))
            while cible is not None and not hasattr(cible, "definir_survol"):
                cible = cible.parentWidget()
        if cible is not self.cible_survol:
            for w, valeur in ((self.cible_survol, False), (cible, True)):
                if w is not None:
                    try:
                        w.definir_survol(valeur)
                    except RuntimeError:        # widget deja supprime
                        pass
            self.cible_survol = cible

    # ------------------------------------------------------------
    # Clic par maintien (dwell) : main immobile sur un bouton -> clic gauche
    # ------------------------------------------------------------
    def maj_dwell(self, pos):
        self.dwell.duree_s = max(0.3, float(self.reglages.get("dwell_s", 1.0)))
        cible = None
        if getattr(self.pile.currentWidget(), "geste_actif", False):
            pos = None                              # zoom / navigation / stylo : pas de clic par maintien
        if pos is not None and self.reglages.get("dwell_actif", True):
            cible = cible_dwell(QApplication.widgetAt(self.conteneur.mapToGlobal(pos)))
            if self._pos_clic is not None:
                d = pos - self._pos_clic
                if math.hypot(d.x(), d.y()) > ECART_REARMEMENT:
                    self._pos_clic = None           # la main a bouge : on peut recliquer
                elif cible is not self.dwell.cible:
                    cible = None                    # nouveau bouton sous la main immobile
        progression, clic = self.dwell.update(cible, time.monotonic())
        self.reticule.definir_progression(progression if progression < 1.0 else 0.0)
        if clic:
            self._pos_clic = QPoint(pos)
            self.clic("gauche")

    # ------------------------------------------------------------
    # Telecommande : Next = clic gauche, Previous = clic droit
    # ------------------------------------------------------------
    def clic(self, bouton, telecommande=False):
        if bouton == "droit":                   # clic droit = retour / annuler
            self.reticule.clic_anime("droit")
            page = self.pile.currentWidget()
            if hasattr(page, "clic_droit"):
                page.clic_droit()
            else:
                self.retour()
            return
        page = self.pile.currentWidget()
        if telecommande and hasattr(page, "touche_suivant"):   # ex. Lesson : Next = page suivante
            self.reticule.clic_anime("gauche")
            page.touche_suivant()
            return
        if self.pointeur is None:
            self.info_touche.setText("No pointer: show your hand to the camera")
            return
        self.reticule.clic_anime("gauche")
        glob = self.conteneur.mapToGlobal(self.pointeur)
        cible = QApplication.widgetAt(glob)
        if cible is not None:                   # clic gauche a la position du reticule
            QTest.mouseClick(cible, Qt.LeftButton, Qt.NoModifier,
                             cible.mapFromGlobal(glob))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress and not event.isAutoRepeat():
            page = self.pile.currentWidget()
            if hasattr(page, "recevoir") and page.recevoir(event):
                return True                     # la page a utilise la touche
            saisie = isinstance(QApplication.focusWidget(), QLineEdit)   # on tape du texte ?
            action = self.telecommande.action(event.key(), secours=not saisie)
            nom = QKeySequence(event.key()).toString() or "?"
            if action:
                self.info_touche.setText("Key %s  ->  %s click" %
                                         (nom, "left" if action == "gauche" else "right"))
                self.clic(action, telecommande=True)
                return True
            if not saisie:
                self.info_touche.setText("Key %s  ->  not assigned (Settings > Remote)" % nom)
        return False

    def closeEvent(self, event):
        self.camera.arreter()
        config.sauver_reglages(self.reglages)
        super().closeEvent(event)