# ============================================================
# page_cours.py : Lesson "Computer Vision" = 6 pages illustrees
#  - texte et schemas dessines en vectoriel (zoom net)
#  - on ecrit / dessine sur la page avec la main (index leve)
#  - zoom a deux doigts (pouce + index) autour de leur milieu
#  - 2 doigts (index+majeur) = page suivante, 3 doigts = page precedente
#  - telecommande : Next / Previous changent de page (sans la main)
# Les gestes viennent de hand_actions.py (qui reutilise hand_tracking.py).
# ============================================================
import math
import time
from PySide6.QtCore import Qt, QPoint, QPointF, QRectF, Signal
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QPen, QFont, QPolygonF,
                           QPicture, QTextDocument, QPalette, QAbstractTextDocumentLayout,
                           QTextOption)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QPushButton, QSlider, QScrollArea)
from hand_actions import ActionsMain, SUIVANT
from interface import theme, icones
from interface.page_dessin import Trait, COULEURS       # on reutilise le trait du dessin libre
from interface.widgets import Panneau, Puce, entete, etiquette, bouton

LARG, HAUT = 1200, 720                  # taille d'une page (unites logiques)
ZOOM_MIN, ZOOM_MAX = 0.5, 4.0

INK, VIN = QColor(theme.ENCRE), QColor(theme.VIN)
PAPIER, BLANC = QColor("#FFFBEF"), QColor("#FFFFFF")
BLEU, VIOLET, ROUGE = QColor("#21809F"), QColor("#8333A0"), QColor("#C42B47")
ORANGE, VERT = QColor("#D4741F"), QColor("#2E9E68")


# ============================================================
# Petits outils de dessin (repere logique 1200 x 720)
# ============================================================
def _police(px, gras=False, titre=False):
    f = QFont(theme.FAMILLE_TITRE if titre else theme.FAMILLE_TEXTE)
    f.setPixelSize(int(px))
    f.setBold(gras)
    return f


def _txt(p, x, y, w, h, s, px=24, col=INK, gras=False, align=Qt.AlignLeft | Qt.AlignTop,
         titre=False):
    """Texte simple (une ou plusieurs lignes) dans un rectangle."""
    opt = QTextOption(align)
    opt.setWrapMode(QTextOption.WordWrap)
    p.setFont(_police(px, gras, titre))
    p.setPen(QColor(col))
    p.drawText(QRectF(x, y, w, h), s, opt)


def _html(p, x, y, w, html, px=22, col=INK):
    """Texte avec <b>gras</b>. Retourne la hauteur utilisee."""
    doc = QTextDocument()
    doc.setDefaultFont(_police(px))
    doc.setDocumentMargin(0)
    doc.setTextWidth(w)
    doc.setHtml(html)
    ctx = QAbstractTextDocumentLayout.PaintContext()
    ctx.palette.setColor(QPalette.Text, QColor(col))
    p.save()
    p.translate(x, y)
    doc.documentLayout().draw(p, ctx)
    p.restore()
    return doc.size().height()


def _puces(p, x, y, w, items, px=21, ecart=8):
    for it in items:
        p.setPen(Qt.NoPen)
        p.setBrush(VIN)
        p.drawEllipse(QPointF(x + 7, y + px * 0.68), 5, 5)
        y += _html(p, x + 26, y, w - 26, it, px) + ecart
    return y


def _fond(p, titre, numero):
    p.fillRect(QRectF(0, 0, LARG, HAUT), PAPIER)
    _txt(p, 60, 20, 980, 90, titre, 52, VIN, titre=True)
    p.setPen(QPen(QColor(theme.OR), 4))
    p.drawLine(60, 112, 1140, 112)
    p.setPen(Qt.NoPen)
    p.setBrush(VIN)
    p.drawEllipse(QPointF(1100, 60), 30, 30)
    _txt(p, 1070, 36, 60, 48, str(numero), 34, QColor(theme.CREME), True, Qt.AlignCenter)


def _carte(p, x, y, w, h, titre=None, col=BLEU):
    """Carte blanche a bordure coloree. Retourne le y du debut du contenu."""
    p.setPen(QPen(col, 3))
    p.setBrush(BLANC)
    p.drawRoundedRect(QRectF(x, y, w, h), 16, 16)
    if titre is None:
        return y + 16
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawRoundedRect(QRectF(x + 14, y + 14, 10, 30), 4, 4)
    _txt(p, x + 34, y + 12, w - 50, 36, titre, 27, col, True)
    return y + 58


def _fleche(p, x0, y0, x1, y1, col=VIN, ep=4):
    p.setPen(QPen(col, ep, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
    a = math.atan2(y1 - y0, x1 - x0)
    pts = [QPointF(x1, y1)] + [QPointF(x1 - 14 * math.cos(a + d), y1 - 14 * math.sin(a + d))
                               for d in (0.5, -0.5)]
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawPolygon(QPolygonF(pts))


def _grille(p, x, y, vals, cell, couleur_fond, px=15, surligne=None):
    """Grille de nombres. couleur_fond(v) -> QColor. surligne = (ligne, col, n)."""
    for r, ligne in enumerate(vals):
        for c, v in enumerate(ligne):
            fond = couleur_fond(v)
            p.setPen(QPen(QColor(120, 100, 110), 1))
            p.setBrush(fond)
            p.drawRect(QRectF(x + c * cell, y + r * cell, cell, cell))
            _txt(p, x + c * cell, y + r * cell, cell, cell, str(v), px,
                 INK if fond.lightness() > 128 else QColor("#FFFFFF"), False, Qt.AlignCenter)
    if surligne:
        r0, c0, n = surligne
        p.setPen(QPen(ROUGE, 4))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(x + c0 * cell, y + r0 * cell, n * cell, n * cell))


_PIX = {}


def _icone(p, nom, x, y, taille, couleur="#FFFFFF"):
    if (nom, couleur) not in _PIX:
        _PIX[(nom, couleur)] = icones.pixmap(nom, couleur, 64)
    pix = _PIX[(nom, couleur)]
    p.drawPixmap(QRectF(x, y, taille, taille), pix, QRectF(pix.rect()))


def _scene(p, x, y, w, h):
    """Petite scene (soleil, route, voiture). Retourne (boite voiture, boite soleil)."""
    p.save()
    chemin = QPainterPath()
    chemin.addRoundedRect(QRectF(x, y, w, h), 10, 10)
    p.setClipPath(chemin)
    p.fillRect(QRectF(x, y, w, h), QColor("#BFE6F5"))
    p.fillRect(QRectF(x, y + h * 0.62, w, h * 0.38), QColor("#8CC98A"))
    p.fillRect(QRectF(x, y + h * 0.70, w, h * 0.16), QColor("#6B6670"))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#F5C542"))
    sx, sy, sr = x + w * 0.82, y + h * 0.2, h * 0.11
    p.drawEllipse(QPointF(sx, sy), sr, sr)
    p.setBrush(ROUGE)
    p.drawRoundedRect(QRectF(x + w * 0.2, y + h * 0.5, w * 0.5, h * 0.2), 8, 8)
    p.drawPolygon(QPolygonF([QPointF(x + w * 0.3, y + h * 0.5), QPointF(x + w * 0.37, y + h * 0.38),
                             QPointF(x + w * 0.55, y + h * 0.38), QPointF(x + w * 0.62, y + h * 0.5)]))
    p.setBrush(QColor("#2B1A24"))
    for cx in (0.32, 0.58):
        p.drawEllipse(QPointF(x + w * cx, y + h * 0.71), h * 0.07, h * 0.07)
    p.restore()
    return (QRectF(x + w * 0.17, y + h * 0.34, w * 0.56, h * 0.46),
            QRectF(sx - sr - 4, sy - sr - 4, 2 * sr + 8, 2 * sr + 8))


def _boite_etiquette(p, r, texte, col):
    p.setPen(QPen(col, 3))
    p.setBrush(Qt.NoBrush)
    p.drawRect(r)
    fond = QRectF(r.x(), r.y() - 22, max(70, len(texte) * 10.5), 22)
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawRect(fond)
    _txt(p, fond.x() + 4, fond.y() + 2, fond.width(), 20, texte, 15, QColor("#FFFFFF"), True)


# ============================================================
# Les 6 pages
# ============================================================
def page_intro(p):
    _fond(p, "What is Computer Vision?", 1)
    y = _carte(p, 60, 135, 520, 250, "Definition", BLEU)
    _html(p, 82, y, 478, "<b>Computer Vision</b> is the field of AI that teaches machines to "
          "<b>see</b>: to extract meaning from images and video, then decide or act.", 24)
    y = _carte(p, 620, 135, 520, 250, "Main tasks", VIOLET)
    _puces(p, 642, y, 478, ["<b>Classification</b>: what is in the image?",
                            "<b>Detection</b>: what and where?",
                            "<b>Segmentation</b>: which pixels belong to what?",
                            "<b>Tracking</b>: follow it over time."], 22)
    _txt(p, 60, 400, 600, 40, "A typical pipeline", 28, VIN, True)
    etapes = [("Image", "Camera frame", BLEU), ("Pre-processing", "Resize, grayscale, blur", VIOLET),
              ("Features", "Edges, corners, keypoints", ORANGE), ("Model", "Classifier or neural net", ROUGE),
              ("Action", "Draw, click, alert", VERT)]
    for i, (nom, sous, col) in enumerate(etapes):
        x = 60 + i * 222.5
        p.setPen(QPen(col.darker(130), 3))
        p.setBrush(col)
        p.drawRoundedRect(QRectF(x, 450, 190, 80), 14, 14)
        _txt(p, x, 450, 190, 80, nom, 24, QColor("#FFFFFF"), True, Qt.AlignCenter)
        _txt(p, x - 6, 540, 202, 50, sous, 18, INK, False, Qt.AlignHCenter | Qt.AlignTop)
        if i < 4:
            _fleche(p, x + 196, 490, x + 226, 490)
    p.setPen(Qt.NoPen)
    p.setBrush(VIN)
    p.drawRoundedRect(QRectF(60, 615, 1080, 76), 18, 18)
    _txt(p, 90, 615, 1020, 76, "In this project: the camera sees the board and your hand; the PC finds "
         "your fingertip and turns it into a pointer.", 23, QColor(theme.CREME), False, Qt.AlignVCenter)


def page_image(p):
    _fond(p, "Image Representation & Processing", 2)
    forme = ["00111100", "01000010", "10100101", "10000001", "10100101", "10011001", "01000010", "00111100"]
    vals = [[(30 + (r * 7 + c * 13) % 25) if ch == "1" else (215 + (r * 11 + c * 5) % 40)
             for c, ch in enumerate(lig)] for r, lig in enumerate(forme)]
    _grille(p, 70, 140, vals, 52, lambda v: QColor(v, v, v), 15)
    _txt(p, 70, 568, 430, 120, "A grayscale image is a matrix of numbers from 0 (black) to 255 (white). "
         "This smiley is just 64 numbers.", 22)
    y = _carte(p, 560, 135, 580, 235, "Color images", ORANGE)
    for i, (nom, v, col) in enumerate((("R", 230, QColor(230, 0, 0)), ("G", 57, QColor(0, 57, 0)),
                                       ("B", 70, QColor(0, 0, 70)))):
        x = 585 + i * 105
        p.setPen(QPen(INK, 2))
        p.setBrush(col)
        p.drawRect(QRectF(x, y, 62, 62))
        _txt(p, x - 10, y + 64, 82, 28, "%s = %d" % (nom, v), 18, INK, True, Qt.AlignCenter)
        if i < 2:
            _txt(p, x + 62, y + 12, 43, 40, "+", 34, INK, True, Qt.AlignCenter)
    _txt(p, 895, y + 12, 40, 40, "=", 34, INK, True, Qt.AlignCenter)
    p.setBrush(QColor(230, 57, 70))
    p.drawRect(QRectF(945, y, 62, 62))
    _txt(p, 580, y + 100, 540, 60, "A pixel mixes Red, Green and Blue (0-255). OpenCV stores B, G, R; "
         "HSV separates color from brightness.", 19)
    y = _carte(p, 560, 390, 580, 300, "Basic processing", BLEU)
    _puces(p, 582, y, 540, ["<b>Resize</b>: fewer pixels = faster.",
                            "<b>Grayscale</b>: 3 values become 1.",
                            "<b>Threshold</b>: pixel &gt; T becomes white, else black.",
                            "<b>Histogram</b>: how many pixels per brightness level.",
                            "<b>Blur</b>: average of the neighbors, reduces noise."], 20)


def page_filtres(p):
    _fond(p, "Filtering & Edge Detection", 3)
    y = _carte(p, 60, 130, 560, 345, "Convolution", VIOLET)
    patch = [[10, 10, 10, 200, 200] for _ in range(5)]
    _grille(p, 80, y + 4, patch, 42, lambda v: QColor(v, v, v), 15, surligne=(1, 1, 3))
    _txt(p, 292, y + 80, 40, 40, "*", 36, INK, True, Qt.AlignCenter)
    _grille(p, 335, y + 40, [[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]], 42,
            lambda v: QColor("#F6D587") if v else QColor("#EEE6C8"), 17)
    _txt(p, 470, y + 80, 34, 40, "=", 34, INK, True, Qt.AlignCenter)
    p.setPen(QPen(ROUGE, 3))
    p.setBrush(QColor("#FFE2E6"))
    p.drawRoundedRect(QRectF(505, y + 70, 95, 56), 10, 10)
    _txt(p, 505, y + 70, 95, 56, "760", 28, ROUGE, True, Qt.AlignCenter)
    _txt(p, 80, y + 220, 520, 70, "Slide a small kernel over the image: multiply and sum. Here (Sobel Gx) "
         "a big value means a vertical edge.", 19)
    y = _carte(p, 650, 130, 490, 345, "Edge detection", ORANGE)
    for i, (nom, aretes) in enumerate((("Original", False), ("Edges", True))):
        x = 672 + i * 232
        p.setPen(QPen(QColor(120, 100, 110), 2))
        p.setBrush(BLANC if aretes else QColor("#E9E9EE"))
        p.drawRect(QRectF(x, y, 205, 140))
        if aretes:
            p.setPen(QPen(INK, 3))
            p.setBrush(Qt.NoBrush)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(BLEU)
        p.drawRoundedRect(QRectF(x + 28, y + 24, 100, 92), 14, 14)
        if not aretes:
            p.setBrush(QColor("#9BD3E8"))
        p.drawEllipse(QPointF(x + 150, y + 70), 30, 30)
        _txt(p, x, y + 142, 205, 26, nom, 19, INK, True, Qt.AlignCenter)
    _txt(p, 672, y + 182, 450, 90, "Edges are places where brightness changes quickly. Sobel measures "
         "the gradient; Canny keeps thin, clean edges.", 19)
    for i, (titre, texte, col) in enumerate((
            ("Gaussian blur", "Averages each pixel with its neighbors. Removes noise before detecting edges.", VIOLET),
            ("Sobel filter", "Kernels Gx and Gy measure how fast brightness changes, horizontally and vertically.", ORANGE),
            ("Canny + contours", "Blur, gradient, thin edges, thresholds. Here: the board is the largest 4-corner contour.", VERT))):
        x = 60 + i * 370
        y = _carte(p, x, 495, 340, 195, titre, col)
        _txt(p, x + 20, y, 300, 130, texte, 19)


def page_detection(p):
    _fond(p, "Object Detection & Classification", 4)
    y = _carte(p, 60, 130, 500, 305, "Classification", BLEU)
    _scene(p, 80, y, 290, 190)
    _txt(p, 385, y + 4, 160, 180, "Output:\ncar  0.93\nroad  0.05\nother  0.02", 20, INK, True)
    _txt(p, 80, y + 200, 460, 40, "One label for the whole image.", 19)
    y = _carte(p, 600, 130, 540, 305, "Detection", ROUGE)
    car, soleil = _scene(p, 620, y, 290, 190)
    _boite_etiquette(p, car, "car 0.93", VERT)
    _boite_etiquette(p, soleil, "sun 0.88", ORANGE)
    _txt(p, 925, y + 4, 200, 190, "Output:\nclass + box + score for every object", 20, INK, True)
    _txt(p, 620, y + 200, 500, 40, "What and where: boxes (x, y, w, h).", 19)
    y = _carte(p, 60, 450, 500, 240, "Overlap (IoU)", VIOLET)
    for r, col in ((QRectF(82, y + 8, 170, 110), BLEU), (QRectF(170, y + 52, 170, 110), ORANGE)):
        c = QColor(col)
        c.setAlpha(110)
        p.setPen(QPen(col, 3))
        p.setBrush(c)
        p.drawRect(r)
    _txt(p, 360, y + 4, 185, 150, "IoU =\noverlap / union\n\nIoU > 0.5:\ncorrect box", 20, INK, True)
    y = _carte(p, 600, 450, 540, 240, "Methods", ORANGE)
    _puces(p, 622, y, 500, ["<b>Classical</b>: HOG + SVM, Haar cascades.",
                            "<b>Deep learning</b>: Faster R-CNN, SSD, YOLO.",
                            "<b>Segmentation</b>: one label per pixel.",
                            "<b>This project</b>: MediaPipe finds 21 hand landmarks."], 19, 6)


def _dalle(p, cx, cy, w, h, n, col):
    """Pile de cartes de caracteristiques (n couches)."""
    for i in range(n - 1, -1, -1):
        p.setPen(QPen(INK, 1.5))
        c = QColor(col)
        c.setAlpha(255 if n == 1 else min(255, 150 + 12 * (n - i)))
        p.setBrush(c)
        p.drawRect(QRectF(cx - w / 2 + i * 6, cy - h / 2 - i * 6, w, h))


def page_cnn(p):
    _fond(p, "Deep Learning & CNNs", 5)
    y = _carte(p, 60, 130, 1080, 265, "Architecture of a CNN", VIOLET)
    blocs = [(110, 110, 3, BLEU, "Input\nimage"), (100, 100, 6, ORANGE, "Conv + ReLU\nfilters"),
             (70, 70, 6, VERT, "Max pool\nsmaller maps"), (60, 60, 10, ORANGE, "Conv + ReLU\nricher features"),
             (40, 40, 10, VERT, "Max pool"), (26, 130, 1, VIOLET, "Dense\n(flatten)"),
             (26, 90, 1, ROUGE, "Softmax\nclass scores")]
    cy = y + 86
    xs = [140 + i * 150 for i in range(len(blocs))]
    for i, (w, h, n, col, lab) in enumerate(blocs):
        _dalle(p, xs[i], cy, w, h, n, col)
        _txt(p, xs[i] - 76, y + 160, 152, 60, lab, 17, INK, True, Qt.AlignHCenter | Qt.AlignTop)
        if i < len(blocs) - 1:
            _fleche(p, xs[i] + w / 2 + n * 6 + 4, cy, xs[i + 1] - blocs[i + 1][0] / 2 - 6, cy, VIN, 3)
    y = _carte(p, 60, 410, 520, 285, "How it works", BLEU)
    _puces(p, 82, y, 480, ["<b>Convolution</b>: learned filters detect edges, textures, parts.",
                           "<b>ReLU</b>: max(0, x) keeps the useful signals.",
                           "<b>Pooling</b>: shrinks maps, tolerates small shifts.",
                           "<b>Dense + softmax</b>: features become class probabilities."], 20)
    y = _carte(p, 600, 410, 540, 285, "Features get richer", ORANGE)
    for i, nom in enumerate(("Edges", "Shapes", "Objects")):
        x = 622 + i * 180
        p.save()
        c = QPainterPath()
        c.addRect(QRectF(x, y, 150, 95))
        p.setClipPath(c)
        p.fillRect(QRectF(x, y, 150, 95), QColor("#F3EEDA"))
        if i == 0:
            p.setPen(QPen(INK, 3))
            for k in range(6):
                p.drawLine(QPointF(x + 10 + k * 25, y + 90), QPointF(x + 35 + k * 25, y + 8))
        elif i == 1:
            p.setPen(QPen(INK, 3))
            p.setBrush(QColor("#9BD3E8"))
            p.drawEllipse(QPointF(x + 45, y + 48), 28, 28)
            p.setBrush(QColor("#F6D587"))
            p.drawRect(QRectF(x + 82, y + 22, 52, 52))
        else:
            _scene(p, x, y, 150, 95)
        p.restore()
        p.setPen(QPen(INK, 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(x, y, 150, 95))
        _txt(p, x, y + 98, 150, 26, nom, 19, INK, True, Qt.AlignCenter)
        if i < 2:
            _fleche(p, x + 154, y + 48, x + 178, y + 48, VIN, 3)
    _txt(p, 622, y + 138, 500, 90, "Training: predict, measure the loss, then backpropagation adjusts the "
         "filters. Famous CNNs: LeNet, AlexNet, ResNet.", 19)


def page_applications(p):
    _fond(p, "Real-World Applications", 6)
    cartes = [("Healthcare", "scan", BLEU, "Find tumors and fractures in X-rays and scans; assist surgeons."),
              ("Autonomous driving", "camera", ROUGE, "Cars detect lanes, pedestrians and signs from cameras in real time."),
              ("Security", "monitor", VIOLET, "Face recognition, intrusion detection, license-plate reading."),
              ("Industry", "settings", ORANGE, "Quality control: spot defects on a production line at high speed."),
              ("Agriculture", "image", VERT, "Drones and cameras estimate crop health and count fruit."),
              ("Interaction", "hand", VIN, "Hand tracking and gestures: this smart whiteboard!")]
    for i, (titre, ico, col, texte) in enumerate(cartes):
        x, y = 60 + (i % 3) * 370, 135 + (i // 3) * 275
        _carte(p, x, y, 340, 250, None, col)
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(x + 52, y + 56), 32, 32)
        _icone(p, ico, x + 34, y + 38, 36)
        _txt(p, x + 96, y + 30, 235, 60, titre, 26, col, True, Qt.AlignLeft | Qt.AlignVCenter)
        _txt(p, x + 20, y + 105, 300, 135, texte, 22)


PAGES = [page_intro, page_image, page_filtres, page_detection, page_cnn, page_applications]


# ============================================================
# Zone d'affichage : page + zoom + traits
# ============================================================
def _dist_segment(pt, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n < 1e-9 else max(0.0, min(1.0, ((pt.x() - a[0]) * dx + (pt.y() - a[1]) * dy) / n))
    return math.hypot(pt.x() - (a[0] + t * dx), pt.y() - (a[1] + t * dy))


class ToileCours(QWidget):
    clique = Signal()                       # clic souris : leve / baisse le stylo (test sans camera)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 340)
        self.page = 0
        self.zoom = 1.0
        self.dec = QPointF(0, 0)            # decalage de la page (pixels ecran)
        self.traits = [[] for _ in PAGES]   # traits de chaque page (repere logique)
        self.trait_courant = None
        self.couleur, self.epaisseur, self.gomme = COULEURS[0], 5, False
        self.stylo = False                  # le stylo ecrit en ce moment
        self.stylo_manuel = False           # Espace / clic souris
        self.focus = None                   # milieu pouce-index pendant le zoom
        self.progression = None             # (sens, 0..1) maintien d'un geste de navigation
        self.toast = None                   # (texte, ton, sens, fin)
        self._images = {}

    # ---------- geometrie ----------
    def _cadre(self):
        w, h = self.width(), self.height()
        s = min((w - 12) / LARG, (h - 12) / HAUT)
        return QRectF((w - LARG * s) / 2, (h - HAUT * s) / 2, LARG * s, HAUT * s), s

    def vers_page(self, local):
        """Point de la fenetre -> point de la page (repere logique)."""
        cadre, s = self._cadre()
        k = s * self.zoom
        return QPointF((local.x() - cadre.x() - self.dec.x()) / k,
                       (local.y() - cadre.y() - self.dec.y()) / k)

    def dans_cadre(self, local):
        return self._cadre()[0].contains(QPointF(local))

    def regler_zoom(self, z, ancre, focus):
        """Zoom z : le point 'ancre' de la page reste sous le point 'focus' de l'ecran."""
        cadre, s = self._cadre()
        self.zoom = min(max(z, ZOOM_MIN), ZOOM_MAX)
        k = s * self.zoom
        self.dec = QPointF(focus.x() - cadre.x() - ancre.x() * k, focus.y() - cadre.y() - ancre.y() * k)
        self._contraindre()
        self.update()

    def _contraindre(self):
        """La page couvre toujours le cadre (zoom >= 1) ou reste centree (zoom < 1)."""
        cadre, s = self._cadre()
        k = s * self.zoom
        if self.zoom < 1:
            self.dec = QPointF((cadre.width() - LARG * k) / 2, (cadre.height() - HAUT * k) / 2)
        else:
            self.dec = QPointF(min(0.0, max(cadre.width() - LARG * k, self.dec.x())),
                               min(0.0, max(cadre.height() - HAUT * k, self.dec.y())))

    def reinit_zoom(self):
        self.zoom, self.dec, self.focus = 1.0, QPointF(0, 0), None
        self.update()

    def resizeEvent(self, e):
        self._contraindre()

    # ---------- traits ----------
    def ajouter(self, pt):
        t = self.trait_courant
        if t is None:
            t = Trait(self.couleur, self.epaisseur)
            t.points.append((pt.x(), pt.y()))
            self.traits[self.page].append(t)
            self.trait_courant = t
        else:
            d = math.hypot(pt.x() - t.points[-1][0], pt.y() - t.points[-1][1])
            if d > 160:                      # saut trop grand : nouveau trait
                self.fin_trait()
                self.ajouter(pt)
            elif d >= 2:
                t.points.append((pt.x(), pt.y()))
        self.update()

    def fin_trait(self):
        self.trait_courant = None

    def effacer_pres(self, pt, rayon=26):
        self.fin_trait()
        gardes = []
        for t in self.traits[self.page]:
            pts = t.points
            touche = (len(pts) == 1 and math.hypot(pt.x() - pts[0][0], pt.y() - pts[0][1]) < rayon) or \
                any(_dist_segment(pt, pts[i], pts[i + 1]) < rayon for i in range(len(pts) - 1))
            if not touche:
                gardes.append(t)
        if len(gardes) != len(self.traits[self.page]):
            self.traits[self.page] = gardes
            self.update()

    def defaire(self):
        self.fin_trait()
        if self.traits[self.page]:
            self.traits[self.page].pop()
            self.update()

    def effacer(self):
        self.fin_trait()
        self.traits[self.page] = []
        self.update()

    def annoncer(self, texte, ton="ok", sens=0):
        self.toast = (texte, ton, sens, time.monotonic() + 1.0)

    # ---------- souris (tests sans camera) ----------
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clique.emit()

    def wheelEvent(self, event):
        pos = event.position()
        self.regler_zoom(self.zoom * 1.15 ** (event.angleDelta().y() / 120.0), self.vers_page(pos), pos)

    # ---------- affichage ----------
    def _image_page(self, i):
        if i not in self._images:           # la page est dessinee une fois, puis rejouee
            pic = QPicture()
            q = QPainter(pic)
            q.setRenderHint(QPainter.Antialiasing)
            PAGES[i](q)
            q.end()
            self._images[i] = pic
        return self._images[i]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        cadre, s = self._cadre()
        chemin = QPainterPath()
        chemin.addRoundedRect(cadre, 14, 14)
        p.save()
        p.setClipPath(chemin)
        p.fillRect(cadre, PAPIER)
        p.translate(cadre.topLeft() + self.dec)
        p.scale(s * self.zoom, s * self.zoom)
        p.drawPicture(0, 0, self._image_page(self.page))
        for t in self.traits[self.page]:
            p.setPen(QPen(QColor(t.couleur), t.epaisseur, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            if len(t.points) == 1:
                p.drawPoint(QPointF(*t.points[0]))
            else:
                p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in t.points]))
        p.restore()
        p.setPen(QPen(QColor(theme.OR), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(cadre, 14, 14)
        self._surimpression(p, cadre)

    @staticmethod
    def _pastille(p, r, texte, fond, couleur=None, px=15):
        p.setPen(Qt.NoPen)
        p.setBrush(fond)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        f = QFont(theme.FAMILLE_TEXTE)
        f.setPixelSize(px)
        f.setBold(True)
        p.setFont(f)
        p.setPen(couleur or QColor(theme.CREME))
        p.drawText(r, Qt.AlignCenter, texte)

    @staticmethod
    def _triangle(p, cx, cy, r, sens, col):
        d = 1 if sens >= 0 else -1
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPolygon(QPolygonF([QPointF(cx + d * r, cy), QPointF(cx - d * r * 0.6, cy - r),
                                 QPointF(cx - d * r * 0.6, cy + r)]))

    def _surimpression(self, p, cadre):
        """Pastilles, milieu du zoom, indication des gestes de navigation."""
        sombre = QColor(58, 13, 32, 215)
        self._pastille(p, QRectF(cadre.left() + 12, cadre.bottom() - 40, 92, 28),
                       "Pen down" if self.stylo else "Pen up",
                       QColor("#2D6A4B") if self.stylo else sombre)
        if abs(self.zoom - 1.0) > 0.01:
            self._pastille(p, QRectF(cadre.right() - 118, cadre.bottom() - 40, 106, 28),
                           "Zoom %d %%" % round(self.zoom * 100), QColor("#1D5A74"))
        if self.focus is not None:                       # milieu pouce-index
            f = self.focus
            p.setBrush(QColor(245, 163, 59, 60))
            p.setPen(QPen(QColor("#F5A33B"), 3))
            p.drawEllipse(f, 24, 24)
            p.drawLine(QPointF(f.x() - 12, f.y()), QPointF(f.x() + 12, f.y()))
            p.drawLine(QPointF(f.x(), f.y() - 12), QPointF(f.x(), f.y() + 12))
        cx = cadre.center().x()
        if self.progression is not None:                 # maintien du geste de navigation
            sens, prog = self.progression
            r = QRectF(cx - 150, cadre.top() + 12, 300, 46)
            self._pastille(p, r, "NEXT PAGE" if sens > 0 else "PREVIOUS PAGE", sombre, px=16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#7EE0A0"))
            p.drawRoundedRect(QRectF(r.x() + 16, r.bottom() - 11, (r.width() - 32) * prog, 5), 2.5, 2.5)
            self._triangle(p, r.right() - 26 if sens > 0 else r.left() + 26, r.center().y() - 4, 9, sens,
                           QColor("#7EE0A0"))
        if self.toast is not None:                       # geste reconnu
            texte, ton, sens, fin = self.toast
            reste = fin - time.monotonic()
            if reste <= 0:
                self.toast = None
                return
            fond = QColor("#2D6A4B") if ton == "ok" else QColor("#8A4B12")
            fond.setAlpha(int(235 * min(1.0, reste / 0.3)))
            r = QRectF(cx - 190, cadre.top() + 68, 380, 64)
            self._pastille(p, r, texte, fond, QColor("#FFFFFF"), px=24)
            if sens:
                self._triangle(p, r.right() - 32 if sens > 0 else r.left() + 32, r.center().y(), 13, sens,
                               QColor("#FFFFFF"))


# ============================================================
# La page
# ============================================================
class PageCours(QWidget):
    parent_page = "accueil"

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.i = 0
        self.actions = ActionsMain()
        self.geste_actif = False        # vrai : pas de clic par maintien (zoom, navigation, stylo)
        self._ancre = self._z0 = None   # zoom en cours

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.puce = Puce("", "info")
        lay.addWidget(entete(app, "Lesson", droite=self.puce))

        corps = QHBoxLayout()
        corps.setSpacing(18)
        lay.addLayout(corps, 1)

        cadre = Panneau((8, 8, 8, 8))
        self.toile = ToileCours()
        self.toile.clique.connect(self.basculer_stylo_manuel)
        cadre.lay.addWidget(self.toile)
        corps.addWidget(cadre, 1)

        # ----- outils (colonne de droite, defilable) -----
        defil = QScrollArea()
        defil.setWidgetResizable(True)
        defil.setFixedWidth(252)
        defil.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        droite = QWidget()
        dl = QVBoxLayout(droite)
        dl.setContentsMargins(0, 0, 8, 0)
        dl.setSpacing(12)
        defil.setWidget(droite)
        corps.addWidget(defil)

        p_stylo = Panneau((14, 14, 14, 14))
        self.btn_stylo = bouton("Hand pen: ON", "rouge", self.basculer_stylo, checkable=True, ico="pencil")
        self.btn_stylo.setChecked(True)
        p_stylo.lay.addWidget(self.btn_stylo)
        grille = QGridLayout()
        grille.setSpacing(8)
        self.pastilles = []
        for k, c in enumerate(COULEURS):
            b = QPushButton()
            b.setFixedSize(40, 40)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet("QPushButton { background: %s; border-radius: 20px; border: 3px solid #5B1035; } "
                            "QPushButton:checked { border: 3px solid #F6D587; }" % c)
            b.clicked.connect(lambda _=False, c=c: self.choisir_couleur(c))
            grille.addWidget(b, k // 3, k % 3, Qt.AlignHCenter)
            self.pastilles.append(b)
        self.pastilles[0].setChecked(True)
        p_stylo.lay.addLayout(grille)
        self.curseur = QSlider(Qt.Horizontal)
        self.curseur.setRange(2, 16)
        self.curseur.setValue(5)
        self.curseur.valueChanged.connect(self.changer_epaisseur)
        p_stylo.lay.addWidget(self.curseur)
        dl.addWidget(p_stylo)

        p_act = Panneau((14, 14, 14, 14))
        g2 = QGridLayout()
        g2.setSpacing(8)
        self.btn_gomme = bouton("Eraser", "orange", self.basculer_gomme, checkable=True, ico="eraser")
        petits = [self.btn_gomme, bouton("Undo", "bleu", self.toile.defaire, ico="undo-2"),
                  bouton("Clear", "violet", self.toile.effacer, ico="trash"),
                  bouton("Zoom 1x", "sombre", self.toile.reinit_zoom, ico="zoom-out")]
        for k, b in enumerate(petits):
            b.setStyleSheet("padding: 10px 4px;")
            g2.addWidget(b, k // 2, k % 2)
        p_act.lay.addLayout(g2)
        dl.addWidget(p_act)

        p_aide = Panneau((14, 12, 14, 12))
        p_aide.lay.addWidget(etiquette("Hand gestures", "h2"))
        p_aide.lay.addWidget(etiquette("Index only: draw\nThumb + index: zoom\nIndex + middle: next page\n"
                                       "3 fingers: previous page", "muted", wrap=True))
        dl.addWidget(p_aide)
        dl.addStretch()

        nav = QHBoxLayout()
        nav.setSpacing(14)
        nav.addStretch()
        nav.addWidget(bouton("Previous", "sombre", self.precedent, ico="arrow-left"))
        self.btn_suivant = bouton("Next", "or", self.suivant, ico="arrow-right")
        self.btn_suivant.setLayoutDirection(Qt.RightToLeft)   # icone a droite
        nav.addWidget(self.btn_suivant)
        nav.addStretch()
        lay.addLayout(nav)

        for b in self.findChildren(QPushButton):     # le clavier ne declenche pas les boutons
            b.setFocusPolicy(Qt.NoFocus)
        self.maj_page()

    # ---------------- pages ----------------
    def maj_page(self):
        self.puce.definir("%d / %d" % (self.i + 1, len(PAGES)), "info")
        self.toile.page = self.i
        self.toile.fin_trait()
        self.toile.reinit_zoom()
        self._ancre = None

    def aller(self, sens):
        """Page suivante (+1) ou precedente (-1) : memes fonctions pour boutons, gestes et telecommande."""
        n = self.i + sens
        if 0 <= n < len(PAGES):
            self.i = n
            self.maj_page()
            self.toile.annoncer(("Next page  %d / %d" if sens > 0 else "Previous page  %d / %d")
                                % (self.i + 1, len(PAGES)), "ok", sens)
        else:
            self.toile.annoncer("Last page" if sens > 0 else "First page", "warn")

    def suivant(self):
        self.aller(+1)

    def precedent(self):
        self.aller(-1)

    def touche_suivant(self):
        """Telecommande, bouton Next : page suivante (appele par app.clic)."""
        self.suivant()

    def clic_droit(self):
        """Telecommande, bouton Previous : page precedente, puis retour au menu."""
        if self.i > 0:
            self.precedent()
        else:
            self.app.retour()

    # ---------------- outils ----------------
    def basculer_stylo(self):
        self.btn_stylo.setText("  Hand pen: " + ("ON" if self.btn_stylo.isChecked() else "OFF"))

    def basculer_stylo_manuel(self):
        self.toile.stylo_manuel = not self.toile.stylo_manuel

    def choisir_couleur(self, c):
        self.toile.couleur, self.toile.gomme = c, False
        self.btn_gomme.setChecked(False)
        for b, cb in zip(self.pastilles, COULEURS):
            b.setChecked(cb == c)
        self.toile.fin_trait()

    def changer_epaisseur(self, v):
        self.toile.epaisseur = v
        self.toile.fin_trait()

    def basculer_gomme(self):
        self.toile.gomme = self.btn_gomme.isChecked()
        self.toile.fin_trait()

    def recevoir(self, event):
        """Espace = lever / baisser le stylo (sans camera)."""
        if event.key() == Qt.Key_Space:
            self.basculer_stylo_manuel()
            return True
        return False

    def a_afficher(self):
        self.actions.reset()
        self.geste_actif = False
        self._ancre = None
        self.toile.focus = self.toile.progression = None
        self.toile.fin_trait()

    # ---------------- appelee par la boucle principale ----------------
    def maj(self):
        s = self.app.suiveur
        t = self.toile
        a = self.actions.update(s.detecteur.etat if s.main_detectee else None, time.monotonic())

        if a.nav:                                             # geste de navigation reconnu
            self.aller(+1 if a.nav == SUIVANT else -1)
        t.progression = ((+1 if a.nav_pose == SUIVANT else -1), a.nav_prog) \
            if a.nav_pose and a.nav_prog > 0 else None

        if a.zoom:
            self.maj_zoom(a, s)
        else:
            self._ancre, t.focus = None, None
        self.maj_dessin(a)
        t.update()

    def maj_zoom(self, a, s):
        m = s.milieu_norm
        if m is None:                                         # doigts hors du tableau : on garde le zoom
            return
        W, H = self.app.conteneur.width(), self.app.conteneur.height()
        f = QPointF(self.toile.mapFrom(self.app.conteneur, QPoint(int(m[0] * W), int(m[1] * H))))
        if self._ancre is None:                               # debut : point de la page sous les doigts
            self._ancre, self._z0 = self.toile.vers_page(f), self.toile.zoom
        self.toile.regler_zoom(self._z0 * a.echelle, self._ancre, f)
        self.toile.focus = f

    def maj_dessin(self, a):
        t, pos = self.toile, self.app.pointeur
        main = self.app.suiveur.main_detectee
        veut = ((a.dessin and main and self.btn_stylo.isChecked()) or t.stylo_manuel) \
            and pos is not None and not a.zoom
        local = t.mapFrom(self.app.conteneur, pos) if pos is not None else None
        veut = bool(veut and local is not None and t.dans_cadre(local))
        t.stylo = veut
        self.geste_actif = a.occupe or veut                  # pas de clic par maintien en dessinant
        if not veut:
            t.fin_trait()
            return
        pt = t.vers_page(QPointF(local))
        if t.gomme:
            t.effacer_pres(pt)
        else:
            t.ajouter(pt)