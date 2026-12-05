# ============================================================
# page_calibration.py : calibrage du tableau + reglage de la main
#  Tableau : detection automatique des 4 coins, ou 4 clics a la main
#  Main    : "Learn hand" regle la couleur de peau sur TA main
#  "Validate" memorise le calibrage (image -> tableau)
# ============================================================
import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QScrollArea
import config
from interface.widgets import (Panneau, Puce, VideoLabel, MiniTableau, entete,
                               etiquette, bouton)

NOMS_COINS = ["top-left", "top-right", "bottom-right", "bottom-left"]


class PageCalibration(QWidget):
    parent_page = "reglages"
    besoin_cadre = True            # la boucle principale cherche aussi le tableau

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.points = []           # coins cliques a la main
        self.msg_jusqua = 0        # un message temporaire reste affiche jusque-la

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.puce_etape = Puce("Step 2 / 2", "info")      # visible seulement au demarrage
        tete = entete(app, "Calibration", retour="reglages", droite=self.puce_etape)
        self.btn_retour = tete.btn_retour
        lay.addWidget(tete)

        corps = QHBoxLayout()
        corps.setSpacing(22)
        lay.addLayout(corps, 1)

        self.video = VideoLabel("Camera offline")
        self.video.clique_image.connect(self.clic_video)
        corps.addWidget(self.video, 1)

        # ----- colonne de droite (defilable) -----
        defil = QScrollArea()
        defil.setWidgetResizable(True)
        defil.setFixedWidth(350)
        defil.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        droite = QWidget()
        dl = QVBoxLayout(droite)
        dl.setContentsMargins(0, 0, 8, 0)
        dl.setSpacing(14)
        defil.setWidget(droite)
        corps.addWidget(defil)

        # ----- tableau -----
        p1 = Panneau()
        p1.lay.addWidget(etiquette("Board", "h2"))
        self.puce_tableau = Puce("Board not found", "off")
        p1.lay.addWidget(self.puce_tableau)
        self.texte_coins = etiquette("No corner", "code")
        self.texte_coins.setMinimumHeight(64)
        p1.lay.addWidget(self.texte_coins)
        self.puce_cal = Puce("Not calibrated", "off")
        p1.lay.addWidget(self.puce_cal)
        p1.lay.addWidget(bouton("Validate", "or", self.valider, ico="check"))
        self.btn_manuel = bouton("Click corners", "violet", self.basculer_manuel,
                                 checkable=True, ico="scan")
        p1.lay.addWidget(self.btn_manuel)
        self.puce_manuel = Puce("", "info")
        self.puce_manuel.hide()
        p1.lay.addWidget(self.puce_manuel)
        p1.lay.addWidget(bouton("Reset", "sombre", self.reset, ico="rotate-ccw"))
        dl.addWidget(p1)

        # ----- main -----
        p2 = Panneau()
        p2.lay.addWidget(etiquette("Hand", "h2"))
        self.puce_main = Puce("No hand", "off")
        p2.lay.addWidget(self.puce_main)
        p2.lay.addWidget(bouton("Learn hand", "orange", self.apprendre, ico="hand"))
        self.btn_masque = bouton("Show mask", "bleu", self.masque, checkable=True, ico="image")
        p2.lay.addWidget(self.btn_masque)
        p2.lay.addWidget(bouton("Default hand", "sombre", self.main_par_defaut, ico="rotate-ccw"))
        self.mini = MiniTableau()
        self.mini.setMinimumHeight(130)
        p2.lay.addWidget(self.mini)
        self.texte_pos = etiquette("Not calibrated", "code")
        p2.lay.addWidget(self.texte_pos)
        self.btn_miroir = bouton("Mirror", "sombre", self.miroir, checkable=True,
                                 ico="arrow-left-right")
        self.btn_miroir.setChecked(bool(app.reglages.get("miroir", True)))
        p2.lay.addWidget(self.btn_miroir)
        dl.addWidget(p2)
        dl.addStretch()

    # ---------------- tableau ----------------
    def valider(self):
        if self.app.suiveur.valider():
            self.puce_cal.definir("Calibration saved", "ok")
            self.app.calibration_validee()          # accueil (demarrage) ou reglages
        else:
            self.puce_cal.definir("No board detected", "warn")

    def a_afficher(self):
        """Au demarrage : pas de bouton Back (le calibrage est obligatoire)."""
        self.btn_retour.setVisible(not self.app.demarrage)
        self.puce_etape.setVisible(self.app.demarrage)

    def reset(self):
        s = self.app.suiveur
        s.reinitialiser()
        s.quitter_manuel()
        self.points = []
        self.btn_manuel.setChecked(False)
        self.puce_manuel.hide()
        self.puce_cal.definir("Not calibrated", "off")

    def basculer_manuel(self):
        s = self.app.suiveur
        self.points = []
        s.points_en_cours = []
        if self.btn_manuel.isChecked():              # on recommence les 4 clics
            s.quitter_manuel()
            self.maj_consigne()
        else:
            s.quitter_manuel()
            self.puce_manuel.hide()

    def maj_consigne(self):
        self.puce_manuel.show()
        if len(self.points) < 4:
            self.puce_manuel.definir("Click %s corner (%d/4)"
                                     % (NOMS_COINS[len(self.points)], len(self.points) + 1), "info")
        else:
            self.puce_manuel.definir("4 corners set - press Validate", "ok")

    def clic_video(self, x, y):
        """Clic sur l'image de la camera : un coin du tableau."""
        if not self.btn_manuel.isChecked() or len(self.points) >= 4:
            return
        self.points.append((x, y))
        s = self.app.suiveur
        s.points_en_cours = list(self.points)
        if len(self.points) == 4:
            s.definir_coins_manuels(self.points)
        self.maj_consigne()

    # ---------------- main ----------------
    def apprendre(self):
        """3 secondes : place ta main dans le carre, la couleur de peau est apprise."""
        self.app.suiveur.lancer_apprentissage(3)

    def masque(self):
        self.app.suiveur.montrer_masque = self.btn_masque.isChecked()

    def main_par_defaut(self):
        self.app.suiveur.detecteur.par_defaut()
        self.app.reglages["peau"] = None
        config.sauver_reglages(self.app.reglages)
        self.puce_main.definir("Default skin color", "info")
        self.msg_jusqua = time.time() + 2.5

    def miroir(self):
        """Retourne l'image de la camera (effet miroir). Le calibrage est refait :
        les coins n'ont plus les memes coordonnees dans l'image retournee."""
        self.app.suiveur.miroir = self.btn_miroir.isChecked()
        self.app.reglages["miroir"] = self.btn_miroir.isChecked()
        config.sauver_reglages(self.app.reglages)
        self.app.effacer_calibration()
        self.puce_main.definir("Mirror %s - calibrate again" % ("ON" if self.btn_miroir.isChecked() else "OFF"), "warn")
        self.msg_jusqua = time.time() + 3

    # ---------------- appelee par la boucle principale ----------------
    def maj(self):
        s = self.app.suiveur
        self.video.afficher_frame(s.image)

        if s.peau_apprise is not None:               # apprentissage termine : on sauvegarde
            self.app.reglages["peau"] = s.peau_apprise
            config.sauver_reglages(self.app.reglages)
            s.peau_apprise = None
            self.puce_main.definir("Hand learned", "ok")
            self.msg_jusqua = time.time() + 2.5

        if s.apprentissage_echoue:
            s.apprentissage_echoue = False
            self.puce_main.definir("No hand in the square - retry", "warn")
            self.msg_jusqua = time.time() + 3

        if s.tableau_detecte:
            self.puce_tableau.definir("Board detected", "ok")
            n = ["TL", "TR", "BR", "BL"]
            c = ["%s (%d,%d)" % (n[i], x, y) for i, (x, y) in enumerate(s.coins)]
            self.texte_coins.setText("%s   %s\n%s   %s" % (c[0], c[1], c[3], c[2]))
        else:
            self.puce_tableau.definir("Board not found", "off")
            self.texte_coins.setText("No corner")

        if s.est_calibre():
            self.puce_cal.definir("Calibration saved", "ok")
        elif self.puce_cal.text() in ("Calibration saved",):
            self.puce_cal.definir("Not calibrated", "off")

        if s.fin_apprentissage is not None:
            self.puce_main.definir("Put your hand in the square", "warn")
        elif time.time() >= self.msg_jusqua:             # sinon : etat en direct
            self.puce_main.definir("Hand detected" if s.main_detectee else "No hand",
                                   "ok" if s.main_detectee else "off")

        if s.pointeur_tableau is not None:
            x, y = s.pointeur_tableau
            self.mini.definir((x, y))
            self.texte_pos.setText("X = %d     Y = %d" % (x, y))
        else:
            self.mini.definir(None)
            self.texte_pos.setText("Not calibrated" if not s.est_calibre() else "-")