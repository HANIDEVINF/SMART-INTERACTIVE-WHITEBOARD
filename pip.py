"""pip.py - Petit ecran de controle dans un coin : a gauche la camera (masque de la main en vert,
croix = position detectee, quadrilatere dore = tableau calibre), a droite le masque brut.
Affiche sur TOUS les ecrans quand app.show_pip est vrai (touche d = afficher/masquer, touche v = changer de coin)."""
import cv2
import numpy as np
import config as C

PIP_W, PIP_H = 220, 165          # taille de chaque vignette (pixels interface)
GAP, LABEL_H, MARGIN = 6, 22, 10
CORNERS = ("bottom_right", "bottom_left", "top_right", "top_left")
TOP_BAR = 96                     # on evite l'entete des ecrans pour les coins du haut


def _place(corner, w, h):
    x = C.UI_W - w - MARGIN if corner.endswith("right") else MARGIN
    y = C.UI_H - h - MARGIN if corner.startswith("bottom") else TOP_BAR
    return x, y


def _text(img, txt, x, y, color=(255, 255, 255), scale=0.45):
    cv2.putText(img, txt, (x + 1, y + 1), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 2, cv2.LINE_AA)
    cv2.putText(img, txt, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def draw_pip(canvas, app):
    total_w, total_h = 2 * PIP_W + GAP + 8, PIP_H + LABEL_H + 8
    x0, y0 = _place(CORNERS[app.pip_corner % len(CORNERS)], total_w, total_h)
    box = np.full((total_h, total_w, 3), (20, 12, 8), np.uint8)
    frame = app.cam_frame

    if frame is None:
        _text(box, "No camera image", 14, total_h // 2, (180, 180, 255), 0.55)
    else:
        fh, fw = frame.shape[:2]
        cam = cv2.resize(frame, (PIP_W, PIP_H), interpolation=cv2.INTER_AREA)
        mpanel = np.zeros((PIP_H, PIP_W, 3), np.uint8)
        n_px = 0
        if app.mask is not None:
            m = cv2.resize(app.mask.astype(np.uint8), (PIP_W, PIP_H), interpolation=cv2.INTER_NEAREST) > 0
            n_px = int(app.mask.sum())
            cam[m] = (cam[m] * 0.35 + np.array([0, 255, 0]) * 0.65).astype(np.uint8)   # main = vert
            mpanel[m] = 255
        sx, sy = PIP_W / fw, PIP_H / fh
        if app.mapper is not None:                                   # contour du tableau calibre
            try:
                quad = [app.mapper.to_image(p) for p in
                        ((0, 0), (C.UI_W, 0), (C.UI_W, C.UI_H), (0, C.UI_H))]
                pts = np.array([[int(x * sx), int(y * sy)] for x, y in quad], np.int32)
                if np.all(np.abs(pts) < 5000):
                    cv2.polylines(cam, [pts], True, (0, 215, 255), 1, cv2.LINE_AA)
            except Exception:
                pass
        found = app.det_pos is not None
        if found:                                                    # croix sur la main detectee
            px, py = int(app.det_pos[0] * sx), int(app.det_pos[1] * sy)
            for img in (cam, mpanel):
                cv2.drawMarker(img, (px, py), (0, 0, 255), cv2.MARKER_CROSS, 16, 2)
        ox = 4
        box[LABEL_H + 4:LABEL_H + 4 + PIP_H, ox:ox + PIP_W] = cam
        box[LABEL_H + 4:LABEL_H + 4 + PIP_H, ox + PIP_W + GAP:ox + 2 * PIP_W + GAP] = mpanel
        _text(box, "CAMERA", ox + 2, 16, (150, 221, 245))
        _text(box, f"MASK {n_px}px", ox + PIP_W + GAP + 2, 16, (150, 221, 245))
        state, col = ("HAND", (0, 255, 0)) if found else ("no hand", (120, 120, 255))
        _text(box, state, ox + 2 * PIP_W + GAP - 62, 16, col)

    cv2.rectangle(box, (0, 0), (total_w - 1, total_h - 1), (90, 172, 212), 2)
    canvas[y0:y0 + total_h, x0:x0 + total_w] = box