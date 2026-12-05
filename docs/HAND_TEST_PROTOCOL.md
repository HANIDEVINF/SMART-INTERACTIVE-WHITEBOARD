# Protocole de test du module main

But : mesurer réellement les performances avec **votre** caméra et **votre** PC, et
obtenir des tableaux (precision, recall, F1, FPR, FPS, latence, stabilité, distance limite)
sans inventer aucun chiffre.

Principe : on enregistre de courts clips (10-20 s) dont on connaît la vérité terrain
image par image (« ground truth » : nombre de mains et geste), puis l'évaluateur fait
tourner le détecteur sur ces clips et compare.

## 1. Préparer

```bat
conda activate smartboard
cd chemin\vers\smart_board
python tools\hand_record.py --list
```

* Mesurer les distances au mètre ruban (caméra → main), noter la caméra utilisée.
* Résolution par défaut 1280x720. Pour comparer, refaire une série avec `--width 640 --height 480`.

## 2. Enregistrer

Commande générale :

```bat
python tools\hand_record.py --scenario <nom> [--distance <cm>] [--light normal|low|strong] [--background light|dark|skin-like|busy] [--glove] [--seconds 15]
```

Dans la fenêtre : **espace** = démarrer (après un compte à rebours de 3 s) / arrêter.
L'étiquette affichée en bas (« GT ») doit toujours correspondre à ce qui est devant la
caméra. Pendant l'enregistrement :

| Touche | Vérité terrain |
|---|---|
| `0` | aucune main (visage seul, objets…) |
| `1` / `2` | une / deux mains |
| `o` `c` `p` `i` | geste OPEN / CLOSED / PARTIAL / POINTING |
| `u` | main présente, geste non évalué (mouvement, transition) |

Les clips vont dans `recordings\<date>\` (`.mp4` + `.labels.csv` + `.json`). Pour corriger une
étiquette après coup : `python tools\hand_label.py recordings\<date>\<clip>.mp4`
(`,` `.` image par image, `[` `]` par 10, la touche d'étiquette modifie le segment courant,
`w` enregistre).

## 3. Scénarios (≈ 30 clips, 30-40 minutes)

| # | Exigence | Commande | Pendant le clip |
|---|---|---|---|
| 1 | une main | `--scenario one_hand` | bouger une main partout dans l'image |
| 2 | deux mains | `--scenario two_hands` | deux mains visibles (touche `2`) |
| 3 | visage seul | `--scenario face_only` | visage seul, tourner la tête, parler, se rapprocher |
| 4 | main + visage | `--scenario hand_and_face` | main à côté puis devant le visage |
| 5 | objets | `--scenario objects` | téléphone, livre, stylo posés / bougés sans main visible (sinon `1`) |
| 6 | objet en main | `--scenario objects_in_hand` | tenir téléphone, stylo, **télécommande** |
| 7 | main cachée | `--scenario partial_hidden` | main derrière un livre, coupée par le bord |
| 8 | entrée / sortie | `--scenario enter_exit` | taper `1` quand la main entre, `0` quand elle sort |
| 9-12 | 4 gestes | `--scenario gesture_open` (puis `gesture_closed`, `gesture_partial`, `gesture_pointing`) | tourner la main : paume, dos, inclinée |
| 13 | changements rapides | `--scenario gesture_sequence` | alterner vite, taper `o` `c` `p` `i` à chaque changement |
| 14-19 | distance | `--scenario distance --distance 15` puis 30, 50, 100, 200, 300 | ouvrir, fermer, pointer (taper la touche du geste) |
| 20 | immobile | `--scenario motion_static --seconds 10` | main ouverte immobile (mesure de la gigue) |
| 21-26 | mouvements | `motion_slow`, `motion_fast`, `motion_lr`, `motion_ud`, `motion_diagonal`, `motion_circle` | mouvement demandé |
| 27-29 | lumière | `--scenario light --light normal` puis `low`, `strong` | mêmes gestes |
| 30-33 | fond | `--scenario background --background light` puis `dark`, `skin-like`, `busy` | « busy » : personnes ou objets qui bougent derrière |
| 34 | gant | `--scenario glove --glove` | gestes avec un gant |
| 35 | paume / dos | `--scenario palm_back` | alterner paume et dos |

Conseils : rester à 50 cm sauf pour les tests de distance ; pour la faible lumière, éteindre
le plafonnier et garder une lampe éloignée ; pour la lumière forte, lampe ou fenêtre face à la
main, jamais derrière.

## 4. Évaluer

```bat
python tools\hand_evaluate.py                      :: tous les clips
python tools\hand_evaluate.py recordings\2026-12-06 --save-video
python tools\hand_evaluate.py --low-light          :: même clips, option faible lumière
python tools\hand_evaluate.py --no-face-check      :: effet de la garde visage
```

Résultats dans `results\eval_<date>\` : `report.md` (tableaux prêts à copier), `summary.json`,
`per_clip.csv`, `frames.csv` et, avec `--save-video`, les vidéos annotées.

## 5. Définition des métriques

Niveau image, « positif » = au moins une main présente.

| Métrique | Formule | Sens |
|---|---|---|
| Precision | TP / (TP + FP) | quand le système dit « main », a-t-il raison ? |
| Recall | TP / (TP + FN) | parmi les images avec une main, combien sont détectées ? |
| F1-score | 2·P·R / (P + R) | compromis entre les deux |
| False Positive Rate | FP / (FP + TN) | images sans main (visage, objets) annoncées « main » à tort |
| Exactitude des gestes | gestes corrects / images avec geste annoté et main détectée | UNKNOWN compte comme une erreur, et son taux est donné à part |
| FPS de traitement | 1000 / temps moyen de traitement d'une image | vitesse du module seul ; en direct, la caméra limite aussi (souvent 30) |
| Latence de traitement | temps de `process()` par image (moyenne, médiane, 95e centile) | retard ajouté par le module |
| Délai de détection | temps entre l'apparition annotée d'une main et son annonce | inclut les 2 images de confirmation |
| Délai de libération | temps entre la disparition annotée et « NO HAND » | inclut le maintien volontaire de 6 images |
| Stabilité | changements de geste par seconde quand le vrai geste ne change pas | brut (image par image) et stabilisé |
| Gigue | écart-type (pixels) de la position de l'index, main immobile | brut et lissé (One-Euro) |
| Distance limite | plus grande distance **enregistrée** où recall ≥ 90 % (et exactitude des gestes ≥ 80 %) | aucune extrapolation |

Les images à moins de 200 ms d'un changement d'étiquette sont ignorées (`--ignore-transition-ms`),
car l'instant exact où une main « apparaît » est ambigu même pour un humain.

## 6. Contrôle rapide sans enregistrement

* `python tools\hand_demo.py` : vérifier en direct HAND DETECTED / NO HAND, le geste, les FPS.
* `python tools\hand_samples.py --size-test --hfov <angle de votre caméra>` : test sur
  photos (dont un visage seul) et estimation de la taille minimale détectable.
* `python -m unittest discover -s tests -v` : tests automatiques.
