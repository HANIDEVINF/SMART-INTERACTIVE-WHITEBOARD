# ============================================================
# reticule.py : la cible qui montre ou pointe la main
# (dessinee par-dessus toute la fenetre, ne bloque pas la souris)
# Un anneau vert se remplit autour du reticule pendant le clic par maintien.
# ============================================================
from PySide6.QtCore import Qt, QPointF, QRectF, QTimer
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import QWidget


class Reticule(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.pos_pointeur = None          # QPoint ou None
        self.progression = 0.0            # clic par maintien : 0..1
        self.onde = None                  # animation du clic : (progression, couleur)
        self.timer_onde = QTimer(self)
        self.timer_onde.timeout.connect(self.avancer_onde)

    def clic_anime(self, bouton):
        """Petit cercle qui s'elargit : montre qu'un clic a ete envoye."""
        couleur = QColor("#7EE0A0") if bouton == "gauche" else QColor("#F58BB0")
        self.onde = [0.0, couleur]
        self.timer_onde.start(16)

    def avancer_onde(self):
        self.onde[0] += 0.07
        if self.onde[0] >= 1.0:
            self.onde = None
            self.timer_onde.stop()
        self.update()

    def definir(self, pos):
        if pos != self.pos_pointeur:
            self.pos_pointeur = pos
            self.update()

    def definir_progression(self, p):
        """Progression du clic par maintien (0 = rien a afficher, 1 = clic)."""
        if abs(p - self.progression) > 0.004 or (p == 0.0 and self.progression != 0.0):
            self.progression = p
            self.update()

    def paintEvent(self, event):
        if self.pos_pointeur is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.pos_pointeur)

        if self.onde is not None:                        # onde du clic
            progression, couleur = self.onde
            couleur = QColor(couleur)
            couleur.setAlpha(int(230 * (1 - progression)))
            p.setPen(QPen(couleur, 5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, 24 + 50 * progression, 24 + 50 * progression)

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 140, 40, 70))             # halo
        p.drawEllipse(c, 34, 34)
        p.setBrush(QColor(255, 120, 40, 110))
        p.drawEllipse(c, 26, 26)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#F5A33B"), 4))             # anneau
        p.drawEllipse(c, 20, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#D8283F"))                    # coeur rouge
        p.drawEllipse(c, 12, 12)
        p.setBrush(QColor("#FFE9B0"))
        p.drawEllipse(c, 4, 4)
        p.setPen(QPen(QColor("#F5A33B"), 3, Qt.SolidLine, Qt.RoundCap))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # petits traits de visee
            p.drawLine(QPointF(c.x() + dx * 26, c.y() + dy * 26),
                       QPointF(c.x() + dx * 40, c.y() + dy * 40))

        if self.progression > 0.0:                       # progression du clic par maintien
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 120), 9))
            p.drawEllipse(c, 46, 46)
            p.setPen(QPen(QColor("#7EE0A0"), 7, Qt.SolidLine, Qt.RoundCap))
            rect = QRectF(c.x() - 46, c.y() - 46, 92, 92)
            p.drawArc(rect, 90 * 16, -int(self.progression * 360 * 16))