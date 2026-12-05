# ============================================================
# board_detection.py : detection des 4 coins du tableau blanc
# Methode 1 (zone claire) : le tableau est la grande zone BLANCHE
#   gris -> flou -> seuil d'Otsu -> fermeture (efface le texte)
#   -> plus grand contour -> 4 coins
# Methode 2 (bords) : Canny -> contours -> rectangle (si la 1 echoue)
# ============================================================
import cv2
import numpy as np


def ordonner_points(pts):
    """Ordre : haut-gauche, haut-droit, bas-droit, bas-gauche."""
    pts = np.array(pts).reshape(4, 2)
    res = np.zeros((4, 2), dtype="int")
    somme = pts.sum(axis=1)            # x + y
    diff = np.diff(pts, axis=1)        # y - x
    res[0] = pts[np.argmin(somme)]     # haut-gauche
    res[2] = pts[np.argmax(somme)]     # bas-droit
    res[1] = pts[np.argmin(diff)]      # haut-droit
    res[3] = pts[np.argmax(diff)]      # bas-gauche
    return res


def _quatre_coins(contour):
    """Transforme un contour quelconque en 4 coins."""
    hull = cv2.convexHull(contour)                       # forme convexe
    perimetre = cv2.arcLength(hull, True)
    for eps in (0.02, 0.03, 0.04, 0.06, 0.08):           # on tolere de plus en plus
        approx = cv2.approxPolyDP(hull, eps * perimetre, True)
        if len(approx) == 4:
            return ordonner_points(approx)
    boite = cv2.boxPoints(cv2.minAreaRect(hull))         # sinon : rectangle englobant
    return ordonner_points(boite.astype(int))


def _par_zone_claire(frame):
    h, w = frame.shape[:2]
    gris = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    flou = cv2.GaussianBlur(gris, (7, 7), 0)
    _, binaire = cv2.threshold(flou, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    binaire = cv2.morphologyEx(binaire, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    binaire = cv2.morphologyEx(binaire, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(binaire, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    meilleur, aire_max = None, 0
    for c in contours:
        aire = cv2.contourArea(c)
        if 0.08 * w * h < aire < 0.97 * w * h and aire > aire_max:
            meilleur, aire_max = c, aire
    if meilleur is None:
        return None
    return _quatre_coins(meilleur)


def _par_bords(frame):
    h, w = frame.shape[:2]
    gris = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    flou = cv2.GaussianBlur(gris, (5, 5), 0)
    bords = cv2.Canny(flou, 40, 120)
    bords = cv2.dilate(bords, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(bords, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    meilleur, aire_max = None, 0
    for c in contours:
        aire = cv2.contourArea(c)
        if aire > 0.05 * w * h and aire > aire_max:
            perimetre = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.03 * perimetre, True)
            if len(approx) == 4:
                meilleur, aire_max = approx, aire
    if meilleur is None:
        return None
    return ordonner_points(meilleur)


def detecter_tableau(frame):
    """Retourne les 4 coins du tableau (HG, HD, BD, BG), ou None."""
    coins = _par_zone_claire(frame)
    if coins is None:
        coins = _par_bords(frame)
    return coins


def lisser(anciens, nouveaux, alpha=0.7):
    """Stabilise les coins : moyenne entre l'ancienne et la nouvelle position."""
    if anciens is None:
        return nouveaux
    if np.abs(anciens - nouveaux).max() > 40:        # gros changement
        return nouveaux
    return (alpha * anciens + (1 - alpha) * nouveaux).astype(int)


def dessiner_tableau(frame, coins, couleur=(150, 210, 140)):
    cv2.polylines(frame, [np.array(coins).reshape(-1, 1, 2)], True, couleur, 3)
    for (x, y) in coins:
        cv2.circle(frame, (int(x), int(y)), 9, (255, 255, 255), -1)
        cv2.circle(frame, (int(x), int(y)), 9, (190, 130, 240), 3)