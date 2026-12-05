# ============================================================
# tracker.py : suivi du pointeur (main) + tableau + calibrage
# Sans interface graphique : on lui donne une image de la camera,
# il retourne la position du doigt sur le tableau (entre 0 et 1).
# ============================================================
import time
import cv2
import numpy as np
from camera import preparer
from board_detection import (detecter_tableau, lisser, dessiner_tableau,
                             ordonner_points)
from hand_detection import DetecteurMain, dessiner_main
from calibration import creer_transformation, image_vers_tableau
import config


class Suiveur:
    def __init__(self):
        self.detecteur = DetecteurMain()   # detection de la main
        self.coins_valides = None     # coins du tableau apres calibrage
        self.M = None                 # matrice image -> tableau
        self.miroir = True            # image retournee (effet miroir) : UNE seule fois, a l'entree

        self.coins = None             # coins detectes (lisses)
        self.rates = 0                # images sans tableau
        self.pt_lisse = None          # doigt lisse (en pixels image)
        self.perdu = 0                # images sans main
        self.dernier_norm = None      # derniere position connue du pointeur

        # coins choisis a la main (clic sur l'image)
        self.manuel = False
        self.coins_manuels = None
        self.points_en_cours = []

        # apprentissage de la couleur de peau
        self.fin_apprentissage = None
        self.peau_apprise = None
        self.apprentissage_echoue = False
        self.montrer_masque = False

        self.tableau_detecte = False
        self.main_detectee = False
        self.pointeur_norm = None     # (x, y) entre 0 et 1, ou None
        self.pointeur_tableau = None  # (x, y) en unites du tableau (si calibre)
        self.milieu_norm = None       # milieu pouce-index (0..1), meme repere que le pointeur
        self.image = None             # derniere image annotee (BGR)

    # ---------------- calibrage ----------------
    def valider(self):
        """Valide le calibrage avec les coins actuellement detectes."""
        if self.coins is None:
            return False
        self.coins_valides = np.array(self.coins).copy()
        self.M = creer_transformation(self.coins)
        return True

    def reinitialiser(self):
        self.coins_valides = None
        self.M = None

    def est_calibre(self):
        return self.M is not None

    def definir_coins_manuels(self, points):
        """4 points cliques par l'utilisateur sur l'image."""
        self.coins_manuels = ordonner_points(points)
        self.manuel = True
        self.points_en_cours = []

    def quitter_manuel(self):
        self.manuel = False
        self.coins_manuels = None
        self.points_en_cours = []

    # ---------------- couleur de peau ----------------
    def lancer_apprentissage(self, secondes=3):
        """Compte a rebours puis apprend la couleur de la main placee dans le carre."""
        self.fin_apprentissage = time.time() + secondes

    # ---------------- analyse d'une image ----------------
    def vider(self):
        """Appelee quand il n'y a pas d'image."""
        self.image = None
        self.main_detectee = False
        self.tableau_detecte = False
        self.pointeur_norm = None
        self.pointeur_tableau = None
        self.milieu_norm = None
        self.pt_lisse = None
        self.dernier_norm = None

    def traiter(self, frame, chercher_tableau=False):
        brut = preparer(frame)               # image sans dessin (sert aux detections)
        if self.miroir:                      # EFFET MIROIR : tout le reste (main, tableau,
            brut = cv2.flip(brut, 1)         # calibrage, apercu, curseur) part de CETTE image
        frame = brut.copy()                  # image sur laquelle on dessine
        h, w = brut.shape[:2]

        # 1) tableau
        if self.manuel and self.coins_manuels is not None:
            self.coins = self.coins_manuels
            self.tableau_detecte = True
            dessiner_tableau(frame, self.coins, (130, 190, 250))
        elif chercher_tableau:
            nouveaux = detecter_tableau(brut)
            if nouveaux is not None:
                self.coins = lisser(self.coins, nouveaux)
                self.rates = 0
                self.tableau_detecte = True
            else:
                self.rates += 1
                if self.rates > 15:
                    self.coins = None
                    self.tableau_detecte = False
            if self.coins is not None:
                dessiner_tableau(frame, self.coins, (150, 210, 140))
        elif self.coins_valides is not None:
            dessiner_tableau(frame, self.coins_valides, (240, 190, 130))
        for (x, y) in self.points_en_cours:
            cv2.circle(frame, (x, y), 8, (0, 200, 255), -1)

        # 2) main
        pointeur, contour = self.detecteur.detecter(brut)
        if self.montrer_masque and self.detecteur.masque is not None:
            vert = np.zeros_like(frame)
            vert[:] = (80, 220, 120)
            zone = self.detecteur.masque > 0
            frame[zone] = (0.45 * frame[zone] + 0.55 * vert[zone]).astype(np.uint8)

        self.pointeur_norm = None
        self.pointeur_tableau = None
        self.milieu_norm = None
        if pointeur is None:
            self.main_detectee = False
            self.pt_lisse = None
            self.perdu += 1
            if self.perdu <= 10:             # main perdue 1 instant : on garde la derniere position
                self.pointeur_norm = self.dernier_norm
        else:
            self.main_detectee = True
            self.perdu = 0
            if self.pt_lisse is None:                 # lissage : moins de tremblements
                self.pt_lisse = pointeur
            else:
                self.pt_lisse = (int(0.5 * self.pt_lisse[0] + 0.5 * pointeur[0]),
                                 int(0.5 * self.pt_lisse[1] + 0.5 * pointeur[1]))
            dessiner_main(frame, self.pt_lisse, contour)
            self.pointeur_norm = self.vers_normalise(self.pt_lisse, w, h)
            self.dernier_norm = self.pointeur_norm
            bouts = self.detecteur.bouts      # milieu pouce-index (zoom a deux doigts)
            if bouts is not None and len(bouts) >= 2:
                milieu = ((bouts[0][0] + bouts[1][0]) / 2, (bouts[0][1] + bouts[1][1]) / 2)
                self.milieu_norm = self.vers_normalise(milieu, w, h, memoriser=False)

        # 3) apprentissage de la couleur de peau (carre au centre + compte a rebours)
        if self.fin_apprentissage is not None:
            reste = self.fin_apprentissage - time.time()
            guide = (w // 2 - 40, h // 2 - 40, w // 2 + 40, h // 2 + 40)
            cv2.rectangle(frame, guide[:2], guide[2:], (100, 220, 255), 3)
            cv2.putText(frame, str(max(1, int(reste) + 1)), (guide[0] + 24, guide[3] - 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.8, (100, 220, 255), 4)
            if reste <= 0:
                resultat = self.detecteur.apprendre(brut, guide)
                if resultat is None:
                    self.apprentissage_echoue = True
                else:
                    self.peau_apprise = resultat
                self.fin_apprentissage = None

        self.image = frame

    def vers_normalise(self, pt, w, h, memoriser=True):
        """Position du doigt (pixels) -> position entre 0 et 1 sur le tableau."""
        if self.M is not None:                        # avec calibrage
            x, y = image_vers_tableau(self.M, pt)
            if memoriser:
                self.pointeur_tableau = (x, y)
            nx, ny = x / config.TAB_L, y / config.TAB_H
            if nx < -0.03 or nx > 1.03 or ny < -0.03 or ny > 1.03:
                return None                           # doigt hors du tableau
        else:                                         # sans calibrage : toute l'image
            nx, ny = pt[0] / w, pt[1] / h             # (le miroir est deja applique a l'image)
        return (min(max(nx, 0.0), 1.0), min(max(ny, 0.0), 1.0))