# Smart Interactive Whiteboard (Python + NumPy + OpenCV)

## Installation
    pip install -r requirements.txt

## Lancer
    python main.py                      # camera choisie dans Settings > Camera (PC par defaut)
    python main.py --sim                # sans camera : la souris est le pointeur
    python main.py --fullscreen --projector-x 1920   # plein ecran sur le projecteur (2e ecran)
Options camera : `--camera-kind pc|usb|phone`, `--camera N`, `--phone-url 192.168.1.20:8080`

UNE seule fenetre : la camera s'affiche dedans (page Settings > Camera, et petit apercu sur toutes les pages : touche `d`).

## Camera : 3 sources (Settings > Camera and preview)
| Source | Quand l'utiliser |
|---|---|
| PC camera | webcam integree (index 0) |
| USB camera | camera externe, ou telephone vu comme webcam (DroidCam USB, Phone Link) : index 1-3 |
| Phone camera | flux Wi-Fi du telephone (appli IP Webcam / DroidCam) : taper `IP:PORT` avec le clavier a l'ecran |
Le choix est memorise dans `camera.json`. Si la camera est inaccessible, l'appli reste utilisable avec la souris.

## Calibration : 2 modes (Settings > Calibration, ou touche `c`)
- **Manual** : 4 croix sont projetees ; cliquer leurs 4 images (HG, HD, BD, BG) dans la vue camera, puis les points
  blancs de controle (erreur affichee). Sans projecteur : cliquer les 4 coins d'une feuille tenue devant la camera.
- **Automatic** : l'ecran projete clignote noir puis blanc ; la difference des deux images donne la zone projetee
  (seuil d'Otsu, composante connexe, coins extremes) -> homographie. Le projecteur doit etre visible par la camera.
Une calibration est liee a la camera utilisee ; elle est refusee si le tableau est trop petit dans l'image.

## Marqueur (Settings > Pick marker color, ou touche `m`)
Cliquer (souris) sur l'objet ou la main dans l'image camera. Choisir un objet VERT ou BLEU : le rouge/rose/orange
est confondu avec l'interface projetee et avec la peau.

## Lecon et images
- Lesson : Prev / Next, Zoom + / Zoom -, Reset, clic sur la diapo = recentrer, Annotate = dessiner sur la vue zoomee.
- Images : Zoom + / Zoom - / Reset, clic = recentrer. Molette de la souris et touches `+` `-` `0` marchent aussi.

## Gestes de la main (MediaPipe)
- **Images et Lesson - zoom** : pincer pouce + index, puis monter la main = Zoom +, la descendre = Zoom - (un cran tous les ~50 px). Relacher la pince pour arreter.
- **Lesson - changer de diapo** : balayer la main vers la GAUCHE = diapo suivante, vers la DROITE = diapo precedente.
- Reglages dans `config.py` : `PINCH_ON/OFF`, `PINCH_STEP`, `SWIPE_DIST`, `SWIPE_WINDOW`, `SWIPE_COOLDOWN`.

## Raccourcis
c = calibration | m = couleur du marqueur | d = apercu camera | Echap = retour | q = quitter
n / p = Next / Previous (secours clavier) | souris : clic gauche = Next, clic droit = Previous

## Ordre de mise en place (mode reel)
1. `python identify_keys.py` -> releve les codes des 2 boutons de la telecommande (keymap.json).
2. `python main.py` : choisir la camera, puis la calibration (manuelle ou automatique), puis la couleur du marqueur.

## Architecture (chaque fichier = une tache)
| Fichier | Role |
|---|---|
| config.py | constantes et reglages |
| camera.py | acquisition : PC / USB / telephone (thread, derniere image) |
| detection.py | HSV, seuillage, morphologie, centroide, lissage (NumPy) |
| mapping.py | homographie DLT/SVD, BoardMapper image<->tableau |
| calibration.py | sauvegarde/validation + detection automatique des coins (Otsu, composantes connexes) |
| remote_input.py / identify_keys.py | boutons telecommande -> "left"/"right" |
| ui.py | primitives de dessin + Button |
| screens_base.py | classe Screen, entete, boutons de navigation |
| screens.py | menus, dessin, images/zoom, cours (zoom), reglages |
| screens_camera.py | page camera, source, calibration manuelle/auto, couleur du marqueur |
| app.py | etat global, pile d'ecrans, clics, etat de la vision |
| main.py | boucle : camera -> detection -> mapping -> UI -> telecommande -> clic |

## Limites a mentionner dans le rapport
Marqueur confondu avec un objet de meme couleur ; sensibilite a l'eclairage ; pas de correction de distorsion de
l'objectif (homographie plane seulement) ; la calibration automatique exige que l'ecran projete soit visible ;
le flux telephone ajoute de la latence ; sans pynput, la telecommande exige le focus de la fenetre.