# ============================================================
# test_hand_logic.py : tests automatiques SANS camera (mains synthetiques)
#   python test_hand_logic.py
# Verifient : classification des 5 categories, invariance a la rotation
# et a l'echelle (distance), rejet des formes non-main, filtre, stabilisation.
# ============================================================
import numpy as np
from hand_config import HandConfig
from hand_gestures import (classifier, est_main_plausible, OPEN, CLOSED, PARTIAL, POINTING, UNKNOWN)
from hand_tracking import OneEuroFilter, GestureStabilizer

CFG = HandConfig()


def doigt(base, replie):
    """4 points MCP, PIP, DIP, TIP d'un doigt qui part vers le haut (y negatif)."""
    angles = (70, 150, 200) if replie else (0, 0, 0)
    pts, p = [np.array(base, float)], np.array(base, float)
    for a, L in zip(angles, (0.40, 0.25, 0.20)):
        p = p + L * np.array([np.sin(np.radians(a)), -np.cos(np.radians(a))])
        pts.append(p.copy())
    return pts


def main_synthetique(pouce, index, majeur, annulaire, auriculaire, echelle=100, angle=0, centre=(320, 300)):
    """21 points (x, y, z) en pixels pour une main avec les doigts demandes tendus (True) ou non."""
    p = [None] * 21
    p[0] = np.array([0.0, 0.0])
    if pouce:
        p[1], p[2], p[3], p[4] = (-0.3, -0.2), (-0.5, -0.45), (-0.75, -0.62), (-1.0, -0.8)
    else:
        p[1], p[2], p[3], p[4] = (-0.3, -0.2), (-0.4, -0.45), (-0.3, -0.6), (-0.15, -0.7)
    bases = {5: (-0.3, -0.95), 9: (0.0, -1.0), 13: (0.28, -0.95), 17: (0.55, -0.85)}
    for (k, b), tendu in zip(bases.items(), (index, majeur, annulaire, auriculaire)):
        for j, q in enumerate(doigt(b, not tendu)):
            p[k + j] = q
    p = np.array([np.asarray(q, float) for q in p])
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    p = p @ np.array([[c, -s], [s, c]]).T * echelle + np.array(centre)
    return np.hstack([p, np.zeros((21, 1))])


CAS = {OPEN: (1, 1, 1, 1, 1), CLOSED: (0, 0, 0, 0, 0), POINTING: (0, 1, 0, 0, 0),
       PARTIAL: (0, 1, 1, 0, 0)}


def test_gestes_rotation_echelle():
    for geste, doigts in CAS.items():
        for angle in (0, 45, 90, 180, 270):
            for echelle in (15, 40, 100, 220):             # ~ loin ... pres
                r = classifier(main_synthetique(*doigts, echelle=echelle, angle=angle), 0.95, 0.0, CFG)
                assert r.gesture == geste, (geste, angle, echelle, r.gesture, r.scores)
    r = classifier(main_synthetique(1, 1, 0, 0, 0), 0.95, 0.0, CFG)
    assert r.gesture == PARTIAL and r.count == 2
    print("OK gestes (4 categories x 5 rotations x 4 echelles)")


def test_unknown():
    p = main_synthetique(1, 1, 1, 1, 1)
    assert classifier(p, 0.95, 0.5, CFG).gesture == UNKNOWN       # main a moitie hors image
    assert classifier(p, 0.30, 0.0, CFG).gesture == UNKNOWN       # confiance trop faible
    print("OK UNKNOWN")


def test_plausibilite():
    p = main_synthetique(1, 1, 1, 1, 1)
    assert est_main_plausible(p, 0.9, 640, 480, CFG)
    assert not est_main_plausible(p, 0.3, 640, 480, CFG)          # score bas
    assert not est_main_plausible(main_synthetique(1, 1, 1, 1, 1, echelle=400), 0.9, 640, 480, CFG)  # trop grand
    ecrase = p.copy()
    ecrase[:, 0] = ecrase[:, 0].mean() + (ecrase[:, 0] - ecrase[:, 0].mean()) * 0.02   # tres plat
    assert not est_main_plausible(ecrase, 0.9, 640, 480, CFG)
    print("OK validation")


def test_filtre():
    rng = np.random.default_rng(0)
    f = OneEuroFilter(CFG.euro_min_cutoff, CFG.euro_beta, CFG.euro_dcutoff)
    brut = 0.5 + rng.normal(0, 0.004, 200)                        # main immobile + bruit
    sortie = [f(x, i / 30) for i, x in enumerate(brut)]
    assert np.std(sortie[30:]) < 0.5 * np.std(brut[30:])
    g = OneEuroFilter(CFG.euro_min_cutoff, CFG.euro_beta, CFG.euro_dcutoff)
    rampe = [g(i / 60, i / 30) for i in range(60)]                # mouvement rapide
    assert abs(rampe[-1] - 59 / 60) < 0.08                        # retard faible
    print("OK filtre One Euro (bruit divise par %.1f)" % (np.std(brut[30:]) / np.std(sortie[30:])))


def test_stabilisation():
    s = GestureStabilizer(CFG)
    t = 0.0
    for _ in range(5):
        t += 1 / 30
        s.update(OPEN, 0.9, t)
    t += 1 / 30
    assert s.update(CLOSED, 0.9, t)[0] == OPEN                    # 1 image isolee ignoree
    for _ in range(CFG.switch_frames):
        t += 1 / 30
        g = s.update(CLOSED, 0.9, t)[0]
    assert g == CLOSED                                            # changement net adopte
    t += 0.1
    assert s.update(UNKNOWN, 0.0, t)[0] == CLOSED                 # UNKNOWN bref : geste garde
    t += 1.0
    assert s.update(UNKNOWN, 0.0, t)[0] == UNKNOWN                # UNKNOWN durable : abandonne
    print("OK stabilisation des gestes")


if __name__ == "__main__":
    test_gestes_rotation_echelle()
    test_unknown()
    test_plausibilite()
    test_filtre()
    test_stabilisation()
    print("TOUS LES TESTS PASSENT")