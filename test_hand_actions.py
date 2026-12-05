# ============================================================
# test_hand_actions.py : tests SANS camera de hand_actions.py
#   python test_hand_actions.py
# ============================================================
from hand_gestures import OPEN, CLOSED, POINTING, PARTIAL
from hand_tracking import HandState
from hand_actions import ActionsMain, SUIVANT, PRECEDENT

DT = 1 / 30


def main(doigts, geste, pince=0.8, predit=False):
    return HandState(track_id=1, gesture=geste, fingers=tuple(bool(d) for d in doigts),
                     n_fingers=sum(doigts), pinch=pince, predicted=predit)


POSES = {"pointer": main((0, 1, 0, 0, 0), POINTING), "zoom": main((1, 1, 0, 0, 0), PARTIAL),
         "v": main((0, 1, 1, 0, 0), PARTIAL), "trois": main((0, 1, 1, 1, 0), PARTIAL),
         "ouverte": main((1, 1, 1, 1, 1), OPEN), "poing": main((0, 0, 0, 0, 0), CLOSED)}


def joue(acts, etat, duree, t0, **kw):
    """Envoie 'etat' pendant 'duree' s ; retourne (t, liste des evenements, derniere Actions)."""
    t, evts, a = t0, [], None
    for _ in range(int(duree / DT)):
        t += DT
        e = etat(t) if callable(etat) else etat
        a = acts.update(e, t)
        if a.nav:
            evts.append(a.nav)
    return t, evts, a


def test_navigation():
    A = ActionsMain()
    t, ev, _ = joue(A, POSES["v"], 0.5, 0)
    assert ev == []                                   # trop court
    t, ev, _ = joue(A, POSES["v"], 0.5, t)
    assert ev == [SUIVANT], ev                        # declenche une seule fois
    t, ev, _ = joue(A, POSES["v"], 3.0, t)
    assert ev == [], ev                               # tenir ne repete pas
    t, _, _ = joue(A, POSES["ouverte"], 0.3, t)
    t, ev, _ = joue(A, POSES["trois"], 0.6, t)
    assert ev == [], ev                               # cooldown + maintien
    t, ev, _ = joue(A, POSES["trois"], 1.6, t)
    assert ev == [PRECEDENT], ev
    t, ev, _ = joue(A, POSES["ouverte"], 3.0, t)      # main ouverte / poing : rien
    t, ev2, _ = joue(A, POSES["poing"], 3.0, t)
    assert ev == [] and ev2 == []
    print("OK navigation (maintien, cooldown, pas de repetition)")


def test_zoom_dessin():
    A = ActionsMain()
    t, _, a = joue(A, POSES["pointer"], 0.5, 0)
    assert a.dessin and not a.zoom
    t, _, a = joue(A, main((1, 1, 0, 0, 0), PARTIAL, 0.8), 0.5, t)
    assert a.zoom and not a.dessin and a.occupe       # zoom : plus de dessin, clics bloques
    t, _, a = joue(A, main((1, 1, 0, 0, 0), PARTIAL, 1.6), 0.6, t)
    assert 1.8 < a.echelle < 2.2, a.echelle           # ecart double -> echelle ~ 2
    t, _, a = joue(A, main((1, 1, 0, 0, 0), PARTIAL, 0.4), 0.8, t)
    assert 0.4 < a.echelle < 0.6, a.echelle           # ecart divise par 2 -> ~ 0.5
    t, _, a = joue(A, POSES["pointer"], 0.5, t)
    assert not a.zoom and not a.dessin                # zoom fini, pause avant de redessiner
    t, _, a = joue(A, POSES["pointer"], 0.8, t)
    assert a.dessin
    print("OK zoom a deux doigts / dessin (exclusion mutuelle)")


def test_main_perdue():
    A = ActionsMain()
    t, _, a = joue(A, POSES["pointer"], 0.5, 0)
    t, _, a = joue(A, None, 0.6, t)
    assert not a.dessin and not a.zoom
    t, ev, _ = joue(A, main((0, 1, 1, 0, 0), PARTIAL, predit=True), 2.0, t)
    assert ev == []                                   # main "predite" = ignoree
    print("OK main perdue")


if __name__ == "__main__":
    test_navigation()
    test_zoom_dessin()
    test_main_perdue()
    print("TOUS LES TESTS PASSENT")