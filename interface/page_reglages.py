# ============================================================
# page_reglages.py : Settings = sous-menu (camera, calibration, remote, reset)
# + reglage du clic par maintien de la main (dwell) : actif / duree
# ============================================================
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout
import config
from interface.widgets import BoutonTuile, Panneau, Puce, bouton, entete, etiquette

DUREE_MIN, DUREE_MAX, PAS = 0.5, 3.0, 0.25


class PageReglages(QWidget):
    parent_page = "accueil"

    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(entete(app, "Settings"))

        # (titre, sous-titre, icone, couleur, action)
        tuiles = [
            ("Camera", "Change the camera", "smartphone", "bleu",
             lambda: app.afficher("camera")),
            ("Calibration", "Recalibrate board and hand", "scan", "violet",
             lambda: app.afficher("calibration")),
            ("Remote", "Learn the buttons", "keyboard", "orange",
             lambda: app.afficher("telecommande")),
            ("Reset", "Clear calibration", "rotate-ccw", "rouge", self.reinitialiser),
        ]
        grille = QGridLayout()
        grille.setHorizontalSpacing(26)
        grille.setVerticalSpacing(22)
        for i, (titre, sous, ico, couleur, action) in enumerate(tuiles):
            t = BoutonTuile(titre, sous, ico, couleur)
            t.clique.connect(action)
            grille.addWidget(t, i // 2, i % 2)

        # ----- clic par maintien de la main -----
        p = Panneau((22, 12, 22, 12))
        ligne = QHBoxLayout()
        ligne.setSpacing(10)
        ligne.addWidget(etiquette("Hand click (hold)", "h2"))
        ligne.addStretch()
        self.btn_dwell = bouton("Hand click: ON", "or", self.basculer_dwell,
                                checkable=True, ico="hand")
        self.btn_dwell.setChecked(bool(app.reglages.get("dwell_actif", True)))
        ligne.addWidget(self.btn_dwell)
        ligne.addWidget(bouton("-", "sombre", lambda: self.changer_duree(-PAS)))
        self.puce_duree = Puce("", "info")
        ligne.addWidget(self.puce_duree)
        ligne.addWidget(bouton("+", "sombre", lambda: self.changer_duree(PAS)))
        p.lay.addLayout(ligne)
        self.maj_dwell()

        cadre = QWidget()
        v = QVBoxLayout(cadre)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(22)
        v.addLayout(grille, 1)
        v.addWidget(p)
        cadre.setMaximumWidth(960)

        centre = QHBoxLayout()
        centre.addStretch(1)
        centre.addWidget(cadre, 6)
        centre.addStretch(1)
        lay.addLayout(centre, 1)

        self.message = etiquette("", "h2", align=Qt.AlignHCenter)
        lay.addWidget(self.message)

    # ---------------- clic par maintien ----------------
    def maj_dwell(self):
        actif = self.btn_dwell.isChecked()
        self.btn_dwell.setText("  Hand click: " + ("ON" if actif else "OFF"))
        self.puce_duree.definir("%.2f s" % float(self.app.reglages.get("dwell_s", 1.0)),
                                "info" if actif else "off")

    def basculer_dwell(self):
        self.app.reglages["dwell_actif"] = self.btn_dwell.isChecked()
        config.sauver_reglages(self.app.reglages)
        self.maj_dwell()

    def changer_duree(self, delta):
        d = float(self.app.reglages.get("dwell_s", 1.0)) + delta
        self.app.reglages["dwell_s"] = round(min(max(d, DUREE_MIN), DUREE_MAX), 2)
        config.sauver_reglages(self.app.reglages)
        self.maj_dwell()

    # ---------------- calibrage ----------------
    def reinitialiser(self):
        self.app.effacer_calibration()
        self.message.setText("Calibration cleared")