# ============================================================
# hand_test.py : banc de test du module main (autonome, sans l'interface PySide6)
#
#   python hand_test.py                       -> webcam 0
#   python hand_test.py --source rtsp://...   -> camera IP
#   python hand_test.py --tag dist_50cm       -> nom du scenario (colonne du CSV)
#   python hand_test.py --metrics results/*.csv   -> calcule Precision/Recall/F1/FPR...
#
# Touches : r = demarrer/arreter l'enregistrement CSV
#           0 = verite terrain "NO_HAND"   1 = OPEN   2 = CLOSED   3 = PARTIAL
#           4 = POINTING                   9 = pas d'etiquette
#           q / Echap = quitter
# Procedure : on affiche la VERITE (ce que l'on fait vraiment) avec les touches
# 0-4 pendant l'enregistrement ; le programme compare avec ce qu'il detecte.
# ============================================================
import argparse
import csv
import glob
import os
import time
from collections import defaultdict
import cv2
import numpy as np
from hand_config import HandConfig
from hand_detection import HandTracker, HAND_CONNECTIONS
from hand_gestures import OPEN, CLOSED, PARTIAL, POINTING, UNKNOWN, NOMS_DOIGTS

COULEURS = {OPEN: (80, 200, 80), CLOSED: (60, 60, 230), PARTIAL: (0, 160, 255),
            POINTING: (230, 200, 40), UNKNOWN: (160, 160, 160)}
VERITE = {ord("0"): "NO_HAND", ord("1"): OPEN, ord("2"): CLOSED,
          ord("3"): PARTIAL, ord("4"): POINTING, ord("9"): ""}
COLONNES = ["time_s", "tag", "gt", "detected", "n_hands", "gesture", "n_fingers",
            "x", "y", "hand_conf", "gesture_conf", "fps", "latency_ms"]


# ------------------------------------------------------------
# Affichage
# ------------------------------------------------------------
def dessiner_main(img, s):
    couleur = COULEURS[s.gesture]
    pts = s.landmarks.astype(int)
    for a, b in HAND_CONNECTIONS:
        cv2.line(img, tuple(pts[a]), tuple(pts[b]), couleur, 2, cv2.LINE_AA)
    for p in pts:
        cv2.circle(img, tuple(p), 3, (255, 255, 255), -1, cv2.LINE_AA)
    x0, y0, x1, y1 = s.bbox
    cv2.rectangle(img, (x0 - 8, y0 - 8), (x1 + 8, y1 + 8), couleur, 2)
    cv2.putText(img, "%s %.2f%s" % (s.gesture, s.gesture_confidence, " (held)" if s.predicted else ""),
                (x0 - 8, max(18, y0 - 14)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, couleur, 2, cv2.LINE_AA)
    for (fx, fy), tendu in zip(s.finger_tips, s.fingers):      # bout de chaque doigt
        cv2.circle(img, (int(fx), int(fy)), 8, (80, 220, 80) if tendu else (90, 90, 90), 2, cv2.LINE_AA)
    tip = (int(s.index_tip[0]), int(s.index_tip[1]))
    cv2.circle(img, tip, 12, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.circle(img, tip, 5, couleur, -1, cv2.LINE_AA)


def panneau(img, lignes):
    h = 22 * len(lignes) + 12
    zone = img[0:h, 0:360].copy()
    cv2.rectangle(img, (0, 0), (360, h), (0, 0, 0), -1)
    cv2.addWeighted(zone, 0.35, img[0:h, 0:360], 0.65, 0, img[0:h, 0:360])
    for i, (texte, couleur) in enumerate(lignes):
        cv2.putText(img, texte, (10, 24 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX,
                    0.55, couleur, 1, cv2.LINE_AA)


def lignes_info(etats, fps, latence, verite, rec, tag):
    blanc = (255, 255, 255)
    if etats:
        s = etats[0]
        ouverts = [n for n, e in zip(NOMS_DOIGTS, s.fingers) if e]
        l = [("HAND DETECTED  (%d)" % len(etats), (80, 220, 80)),
             ("Position  X=%d  Y=%d" % s.center, blanc),
             ("Index tip X=%d  Y=%d" % s.index_tip, blanc),
             ("Fingers open: %d  %s" % (s.n_fingers, ",".join(ouverts)), blanc),
             ("Gesture: %s" % s.gesture, COULEURS[s.gesture]),
             ("Confidence hand %.2f / gesture %.2f" % (s.confidence, s.gesture_confidence), blanc)]
    else:
        l = [("NO HAND", (80, 80, 240))]
    l += [("FPS %.1f   latency %.1f ms" % (fps, latence), blanc),
          ("Truth: %s   tag: %s" % (verite or "-", tag), (0, 220, 255))]
    if rec:
        l.append(("REC", (0, 0, 255)))
    return l


# ------------------------------------------------------------
# Metriques
# ------------------------------------------------------------
def _prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def calculer_metriques(lignes, titre):
    lignes = [r for r in lignes if r["gt"]]               # seulement les images etiquetees
    if not lignes:
        return
    tp = fp = fn = tn = 0
    for r in lignes:
        vrai, pred = r["gt"] != "NO_HAND", r["detected"] == "1"
        tp += vrai and pred
        fp += (not vrai) and pred
        fn += vrai and not pred
        tn += (not vrai) and not pred
    p, rec, f1 = _prf(tp, fp, fn)
    fpr = fp / (fp + tn) if fp + tn else 0.0
    fps = [float(r["fps"]) for r in lignes]
    lat = [float(r["latency_ms"]) for r in lignes]
    print("\n=== %s  (%d images etiquetees) ===" % (titre, len(lignes)))
    print("Presence de main : Precision %.3f  Recall %.3f  F1 %.3f  FPR %.3f  (TP=%d FP=%d FN=%d TN=%d)"
          % (p, rec, f1, fpr, tp, fp, fn, tn))
    print("FPS moyen %.1f   latence moyenne %.1f ms   p95 %.1f ms"
          % (np.mean(fps), np.mean(lat), np.percentile(lat, 95)))
    gestes = [r for r in lignes if r["gt"] in (OPEN, CLOSED, PARTIAL, POINTING) and r["detected"] == "1"]
    if gestes:
        ok = sum(r["gt"] == r["gesture"] for r in gestes)
        print("Gestes : exactitude %.3f sur %d images (main detectee)" % (ok / len(gestes), len(gestes)))
        for g in (OPEN, CLOSED, PARTIAL, POINTING):
            tpg = sum(r["gt"] == g and r["gesture"] == g for r in gestes)
            fpg = sum(r["gt"] != g and r["gesture"] == g for r in gestes)
            fng = sum(r["gt"] == g and r["gesture"] != g for r in gestes)
            pg, rg, fg = _prf(tpg, fpg, fng)
            print("   %-9s Precision %.3f  Recall %.3f  F1 %.3f" % (g, pg, rg, fg))


def mode_metriques(motifs):
    fichiers = sorted(f for m in motifs for f in glob.glob(m))
    if not fichiers:
        print("Aucun fichier CSV trouve.")
        return
    par_tag, tout = defaultdict(list), []
    for f in fichiers:
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                par_tag[r["tag"]].append(r)
                tout.append(r)
    for tag, lignes in sorted(par_tag.items()):
        calculer_metriques(lignes, "scenario : " + tag)
    if len(par_tag) > 1:
        calculer_metriques(tout, "TOUS LES SCENARIOS")


# ------------------------------------------------------------
# Boucle principale
# ------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="0", help="numero de webcam ou URL rtsp://")
    ap.add_argument("--width", type=int, default=0, help="reduit l'image a cette largeur (0 = native)")
    ap.add_argument("--hands", type=int, default=2, help="nombre maximal de mains")
    ap.add_argument("--conf", type=float, default=0.6, help="seuil de detection")
    ap.add_argument("--tag", default="test", help="nom du scenario (ex: dist_50cm_lumiere_faible)")
    ap.add_argument("--out", default="results", help="dossier des CSV")
    ap.add_argument("--metrics", nargs="+", help="calcule les metriques de ces CSV et quitte")
    a = ap.parse_args()
    if a.metrics:
        return mode_metriques(a.metrics)

    from camera import Camera                      # camera du projet (webcam ou RTSP)
    cfg = HandConfig(max_hands=a.hands, detection_conf=a.conf, process_width=a.width)
    tracker = HandTracker(cfg)
    if not tracker.disponible:
        return print("Detecteur de main indisponible (voir messages ci-dessus).")
    cam = Camera()
    cam.connecter(a.source)

    fps, dernier_t, dernier_n = 0.0, time.perf_counter(), -1
    verite, fichier, writer, t_rec = "", None, None, 0.0
    while True:
        frame = cam.lire()
        if frame is None or cam.numero == dernier_n:
            if cam.etat == "echec":
                print("Camera :", cam.erreur)
                break
            if cv2.waitKey(5) & 0xFF in (27, ord("q")):
                break
            continue
        dernier_n = cam.numero
        etats = tracker.process(frame)
        maintenant = time.perf_counter()
        fps = 0.9 * fps + 0.1 / max(maintenant - dernier_t, 1e-6) if fps else 1 / max(maintenant - dernier_t, 1e-6)
        dernier_t = maintenant

        for s in etats:
            dessiner_main(frame, s)
        panneau(frame, lignes_info(etats, fps, tracker.latency_ms, verite, writer is not None, a.tag))

        if writer:
            s = etats[0] if etats else None
            writer.writerow([round(maintenant - t_rec, 3), a.tag, verite, int(s is not None), len(etats),
                             s.gesture if s else "", s.n_fingers if s else "",
                             int(s.center[0]) if s else "", int(s.center[1]) if s else "",
                             "%.3f" % s.confidence if s else "", "%.3f" % s.gesture_confidence if s else "",
                             "%.1f" % fps, "%.1f" % tracker.latency_ms])
        cv2.imshow("Hand test", frame)

        k = cv2.waitKey(1) & 0xFF
        if k in (27, ord("q")):
            break
        if k in VERITE:
            verite = VERITE[k]
        if k == ord("r"):
            if writer:
                fichier.close()
                writer = None
                print("Enregistrement termine. Calcul : python hand_test.py --metrics", chemin)
            else:
                os.makedirs(a.out, exist_ok=True)
                chemin = os.path.join(a.out, "%s_%s.csv" % (a.tag, time.strftime("%H%M%S")))
                fichier = open(chemin, "w", newline="", encoding="utf-8")
                writer = csv.writer(fichier)
                writer.writerow(COLONNES)
                t_rec = time.perf_counter()
    if fichier:
        fichier.close()
    cam.arreter()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()