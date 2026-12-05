# Module de détection, suivi et reconnaissance des gestes de la main

Dossier : `core/hand_tracking/` (module autonome) + outils dans `tools/` + tests dans `tests/`.

Le module détecte les mains, extrait 21 points anatomiques (landmarks) par main, suit chaque
main dans le temps, décide quels doigts sont ouverts et reconnaît les gestes
**OPEN, CLOSED, PARTIAL, POINTING, UNKNOWN**. Il ne contient aucun code d'interface
graphique : le tableau blanc (ou n'importe quel autre programme) récupère un objet
`FrameResult` à chaque image.

---

## 1. Pourquoi cette méthode

Le détecteur existant (`core/detection.py`) segmente la couleur de peau (YCrCb). Il est
rapide et entièrement codé à la main, mais **un visage, un bras ou un fond beige ont la
même couleur qu'une main** : il ne peut pas, par principe, distinguer une main d'un visage.

La nouvelle méthode reconnaît la **forme anatomique** de la main :

1. un réseau de neurones détecte une **paume** (objet rigide, presque carré, très
   différent d'un visage) ;
2. un second réseau place **21 points anatomiques** (poignet, articulations, bouts
   des doigts) ;
3. nos propres règles géométriques (NumPy) vérifient que le squelette est plausible,
   décident quels doigts sont tendus et classent le geste ;
4. des filtres temporels stabilisent la position et le geste.

La couleur de peau n'intervient nulle part : une main gantée peut être détectée, un
visage n'a pas de doigts.

Le détecteur couleur de peau reste disponible et inchangé ; le nouveau module est une
option (voir §7).

---

## 2. Architecture

```
caméra ──► camera.py ──► detector.py ──────────► validation.py ──► gestures.py ──► tracker.py ──► FrameResult
(OpenCV)   VideoSource   MediaPipe Hand            main ou pas ?     doigts +        identités,     (types.py)
                         Landmarker (21 pts)       (score, anatomie,  geste par       confirmation,
                         + Face Detector           garde visage)      image           maintien, lissage,
                                                                                      vote du geste
                                                   pipeline.py : HandTracker enchaîne tout
                                                   visualization.py : dessin (outils de test)
                                                   adapter.py : pont optionnel vers le tableau blanc
```

| Fichier | Responsabilité |
|---|---|
| `config.py` | tous les paramètres (résolution, nombre de mains, seuils), lecture/écriture JSON |
| `camera.py` | initialisation de la caméra / d'une vidéo, résolution réelle, FPS mesuré |
| `detector.py` | appel de MediaPipe (mains + visages), conversion en tableaux NumPy, amélioration faible lumière |
| `landmarks.py` | numérotation des 21 points, connexions, angles, taille de la main, boîtes |
| `validation.py` | rejet des faux positifs (score, anatomie, superposition avec un visage) |
| `gestures.py` | score d'extension de chaque doigt, règles des 5 gestes, gestion de l'incertitude |
| `filters.py` | filtre One-Euro (position), vote majoritaire (geste) |
| `tracker.py` | association des mains d'une image à l'autre, confirmation, maintien après perte |
| `pipeline.py` | `HandTracker` : point d'entrée unique |
| `types.py` | interface de sortie : `FrameResult`, `HandState`, `FingerState`, `Gesture` |
| `evaluation.py` | calcul des métriques (precision, recall, F1, FPR, latence, stabilité, gigue) |
| `visualization.py` | dessin des résultats sur l'image |
| `adapter.py` | même interface que `HandDetector` pour l'application du tableau blanc |
| `models/` | fichiers des réseaux MediaPipe (`hand_landmarker.task`, `blaze_face_short_range.tflite`) |

---

## 3. Bibliothèques utilisées et justification

### 3.1 MediaPipe (Google), version 1.3.0, API « Tasks »

**Hand Landmarker** (`mediapipe.tasks.python.vision.HandLandmarker`) : modèle officiel
`hand_landmarker.task` (fourni dans `models/`, licence Apache 2.0). Il contient deux réseaux :

* **Détecteur de paume (BlazePalm)**. Réseau convolutif de type SSD (détection d'objets en
  une passe). Il détecte la paume plutôt que la main entière, car une paume est rigide et
  de forme simple, alors qu'une main articulée prend une infinité de formes. Cette étape
  est la raison principale pour laquelle un visage n'est pas pris pour une main.
* **Modèle de landmarks**. Réseau convolutif de régression appliqué au recadrage autour de
  la paume. Il donne : 21 points en coordonnées image (x, y normalisés 0..1, z relatif),
  les mêmes 21 points en **coordonnées 3D métriques** (« world landmarks », en mètres,
  origine au centre de la main), un **score de présence** (« y a-t-il vraiment une main
  dans ce recadrage ? ») et la **latéralité** (main gauche ou droite) avec son score.

Mode utilisé : `RunningMode.VIDEO` (`detect_for_video(image, timestamp_ms)`). Les points de
l'image t servent à recadrer l'image t+1 : le détecteur de paume n'est relancé que lorsque
le suivi est perdu. C'est plus rapide et plus stable qu'une détection indépendante sur
chaque image.

Les trois seuils (dans `config.py`, section `detector`) :

| Paramètre | Rôle | Valeur |
|---|---|---|
| `min_detection_confidence` | score minimal du détecteur de paume pour créer une main | 0.6 |
| `min_presence_confidence` | score minimal de présence d'une main dans le recadrage | 0.6 |
| `min_tracking_confidence` | en dessous, le suivi est considéré perdu et la paume est recherchée à nouveau | 0.5 |

Latéralité : le modèle suppose une image en miroir (comme une webcam en mode selfie).
C'est pourquoi `camera.mirror = true` par défaut : « Right » correspond alors à la vraie
main droite de la personne.

**Face Detector (BlazeFace short range)** (`vision.FaceDetector`, modèle
`blaze_face_short_range.tflite`, ~230 Ko). Utilisé uniquement comme sécurité : il donne les
boîtes des visages, affichées dans la démo, et rend plus exigeante l'acceptation d'une
« main » posée sur un visage (§4.1). Exécuté une image sur 3 pour ne pas ralentir.

Pourquoi MediaPipe et pas un modèle à entraîner (YOLO, etc.) : modèle déjà entraîné sur un
très grand nombre de mains, fonctionne en temps réel sur CPU, donne directement les 21
points anatomiques exigés par le cahier des charges, aucune base de données à constituer.

Pourquoi pas `GestureRecognizer` de MediaPipe : ses catégories (« Thumb_Up »,
« Victory »…) ne correspondent pas aux nôtres (OPEN / CLOSED / PARTIAL / POINTING) et il ne
dit pas quels doigts sont ouverts. Nos règles géométriques sont explicables et donnent
l'état de chaque doigt.

### 3.2 OpenCV

| Fonction | Utilisation |
|---|---|
| `cv2.VideoCapture` | lecture de la webcam (DirectShow sous Windows) ou d'une vidéo |
| `cap.set(CAP_PROP_FRAME_WIDTH/HEIGHT/FPS/FOURCC)` | résolution 1280x720, MJPG (souvent nécessaire pour 720p à 30 FPS) |
| `cv2.flip` | effet miroir |
| `cv2.cvtColor` | BGR → RGB pour MediaPipe ; BGR ↔ LAB pour l'amélioration faible lumière |
| `cv2.createCLAHE` | égalisation adaptative d'histogramme limitée en contraste, sur la luminance L, option faible lumière |
| `cv2.line/circle/rectangle/putText` | affichage des résultats |
| `cv2.VideoWriter` | enregistrement des vidéos de test |

### 3.3 NumPy

Toute la géométrie écrite par nous : normes (`np.linalg.norm`), angles par produit
scalaire (`arccos(v1·v2 / |v1||v2|)`), moyennes, statistiques des métriques.

---

## 4. Algorithmes écrits dans le module

### 4.1 Validation : est-ce vraiment une main ? (`validation.py`)

Un candidat renvoyé par MediaPipe est rejeté si :

1. **score de main trop faible** : score de latéralité < 0.55 ;
2. **trop petit** : paume < 12 pixels, les points ne sont plus fiables ;
3. **anatomie impossible** : largeur de paume / longueur de paume hors de [0.30, 1.40], ou
   longueur d'un doigt / longueur de paume hors de [0.30, 1.80] (intervalles larges,
   valables pour enfants et adultes, qui ne refusent que des squelettes aberrants) ;
4. **garde visage** : si la boîte du candidat est couverte à 50 % ou plus par un visage
   détecté, il faut un score ≥ 0.80. Une vraie main devant le visage (score élevé) est
   acceptée, un visage ou une oreille pris pour une paume ne l'est pas.

Chaque rejet est affiché en rouge avec sa raison dans la démo et compté dans les résultats.

### 4.2 État de chaque doigt (`gestures.py`)

Calculé sur les **world landmarks 3D**, ce qui rend le résultat indépendant de
l'orientation de la main dans l'image et de la distance.

Pour l'index, le majeur, l'annulaire et l'auriculaire (articulations MCP → PIP → DIP → TIP) :

* **indice de courbure** : somme des angles de flexion aux articulations PIP et DIP
  (0° = doigt droit). ≤ 45° → tendu (1), ≥ 120° → plié (0), linéaire entre les deux ;
* **indice de portée** : distance (bout du doigt → poignet) / distance (PIP → poignet).
  Un doigt tendu prolonge la main (≥ 1.25), un doigt replié ramène son bout vers la
  paume (≤ 0.95) ;
* score = 0.6 × courbure + 0.4 × portée.

Pour le pouce, la courbure seule ne suffit pas (un pouce replié contre l'index peut rester
droit). On mesure donc surtout la **distance du bout du pouce à l'articulation la plus
proche des quatre autres doigts**, divisée par la longueur de la paume (≤ 0.25 → replié,
≥ 0.55 → écarté) ; score = 0.25 × courbure + 0.75 × distance.

Décision : score ≥ 0.60 → **ouvert**, ≤ 0.40 → **fermé**, entre les deux → **indécis**.
Un doigt dont le bout sort de l'image est aussi **indécis** (le modèle extrapole les points
hors champ, on ne leur fait pas confiance).

### 4.3 Geste (`gestures.py`)

| Geste | Règle |
|---|---|
| OPEN | 5 doigts ouverts |
| CLOSED | aucun doigt ouvert |
| POINTING | index ouvert, majeur, annulaire et auriculaire fermés (pouce libre) |
| PARTIAL | tous les autres cas (1 à 4 doigts, pouce seul, V, 3 doigts…) |
| UNKNOWN | voir ci-dessous |

Gestion de l'incertitude : pour les doigts indécis (au plus 2), **toutes les combinaisons
ouvert/fermé sont essayées**. Si elles donnent toutes le même geste, il est gardé (exemple :
POINTING ne dépend pas du pouce), sinon le résultat est **UNKNOWN**. Le geste est aussi
UNKNOWN si la paume fait moins de 28 pixels (main trop loin : les points sont trop
imprécis pour juger les doigts). Le système préfère donc dire « je ne sais pas » plutôt que
de se tromper.

Confiance du geste = moyenne de |2 × score − 1| sur les doigts décidés × score de la main.

### 4.4 Stabilisation (`filters.py`)

* **Position : filtre One-Euro** (Casiez, Roussel, Vogel, CHI 2012), appliqué au centre de la
  paume et au bout de l'index. Filtre passe-bas exponentiel dont la fréquence de coupure
  augmente avec la vitesse : `fc = min_cutoff + beta × |vitesse|`. Main immobile → fort
  lissage, pas de tremblement ; main rapide → peu de lissage, peu de retard. Il utilise les
  vrais horodatages, donc il se comporte pareil à 15 ou 60 FPS.
* **Geste : vote majoritaire** sur les 5 dernières images. Un nouveau geste n'est accepté que
  s'il obtient 3 voix : une image fausse isolée ne change jamais la sortie, et un vrai
  changement est pris en compte en 3 images (~100 ms à 30 FPS). Les images UNKNOWN ne votent
  pas ; le dernier geste fiable est conservé 400 ms puis la sortie passe à UNKNOWN.
  Le nombre de doigts est stabilisé de la même façon.

### 4.5 Suivi multi-mains (`tracker.py`)

* Association image à image par **plus proche voisin glouton** sur le centre de paume
  (distance ≤ 25 % de la diagonale de l'image, petite pénalité si la latéralité change).
  Chaque main garde un **identifiant** (#1, #2) et ses propres filtres.
* **Confirmation** : une main n'est annoncée qu'après 2 images consécutives, donc une
  détection parasite isolée n'est jamais signalée.
* **Maintien** : une main perdue est conservée 6 images (état « held », affiché en gris) :
  un flou de mouvement ponctuel ne fait pas disparaître le pointeur. Ensuite elle est
  supprimée, et une main qui réapparaît repart avec des filtres neufs (pas de « saut »
  lissé depuis l'ancienne position).

---

## 5. Interface de sortie

```python
from core.hand_tracking import HandTracker, HandTrackingConfig

cfg = HandTrackingConfig.load("config/hand_tracking.json")
with HandTracker(cfg) as tracker:
    result = tracker.process(frame_bgr)      # une image BGR (numpy) -> FrameResult
    result.status            # "HAND DETECTED" | "NO HAND"
    result.hands             # liste de HandState (mains confirmées)
    result.faces_px          # boîtes des visages vus
    result.rejected          # candidats refusés + raison
    result.inference_ms, result.total_ms
    hand = result.primary    # la main à suivre (ou None)
    if hand:
        hand.palm_center_px, hand.palm_center_norm   # position de la main (lissée)
        hand.index_tip_px, hand.index_tip_norm       # point de pointage (lissé)
        hand.gesture, hand.gesture_confidence        # Gesture.POINTING, 0.87
        hand.finger_count, hand.fingers              # 1, [FingerState(thumb, extended=False, ...), ...]
        hand.detection_confidence, hand.handedness, hand.status, hand.track_id
        hand.landmarks_px, hand.world_landmarks, hand.bbox_px, hand.velocity_px_s
    result.to_dict()         # tout en dictionnaire (JSON)
```

`primary` choisit la main vue dans l'image courante la plus ancienne (identité stable) ;
`tracking.primary_hand = "Right"` permet d'imposer la main qui tient la télécommande.

---

## 6. Paramètres (`config/hand_tracking.json`)

| Section | Paramètres principaux |
|---|---|
| `camera` | `source` (0, 1 ou fichier vidéo), `width`, `height` (1280x720 par défaut), `fps`, `mirror`, `backend` |
| `detector` | `max_hands` (2), les 3 seuils MediaPipe, `enhance_low_light`, `use_gpu` |
| `validation` | `min_handedness_score`, `anatomy_check`, `min_hand_size_px`, `face_check`, `face_overlap`, `near_face_min_score`, `face_every_n_frames` |
| `gesture` | seuils de score des doigts, angles, `min_hand_size_px`, `window`, `min_votes`, `hold_ms` |
| `tracking` | `confirm_frames`, `hold_frames`, `max_match_distance`, paramètres One-Euro, `primary_hand` |
| `display` | éléments dessinés dans la démo |

Les outils acceptent aussi `--source`, `--width`, `--height`, `--max-hands`, `--low-light`,
`--no-face-check`, `--no-mirror`, `--min-detection`, `--config`.

---

## 7. Intégration dans le tableau blanc (optionnelle)

Rien ne change tant qu'on ne le demande pas. Dans l'application : **Settings → Detection →
Method → « Hand landmarks (MediaPipe) »**, et **Pointer = top** pour pointer avec le bout de
l'index (« centroid » = centre de la paume). `adapter.LandmarkPointerDetector` fournit le
même `DetectionResult` que le détecteur couleur de peau, donc calibration, mapping,
télécommande / clic souris et dessin fonctionnent sans modification. Si MediaPipe n'est pas
installé, l'application affiche un message et revient automatiquement à la couleur de peau.

Fichiers de l'application modifiés : `ui/services.py` (choix du détecteur selon la méthode),
`ui/settings_dialog.py` (nouvelle entrée du menu), `ui/main_window.py` (affichage du message).

---

## 8. Installation (Windows, Anaconda)

```bat
conda create -n smartboard python=3.12 -y
conda activate smartboard
cd chemin\vers\smart_board
python -m pip install -r requirements.txt -r requirements-hand.txt
python -m unittest discover -s tests -v
python tools\hand_demo.py
```

* MediaPipe ≥ 0.10.30 fournit pour Windows une roue `py3-none-win_amd64`, non liée à une
  version de Python : Python 3.10 à 3.13 conviennent. Testé ici avec mediapipe 1.3.0 et
  Python 3.13 (Linux) ; pas de caméra dans l'environnement de développement.
* MediaPipe installe `opencv-contrib-python`, qui fournit le même module `cv2` que
  `opencv-python`. Si `import cv2` échoue après l'installation :
  `pip uninstall -y opencv-python opencv-contrib-python` puis
  `pip install opencv-contrib-python`.
* Si `import mediapipe` donne une erreur de DLL : installer le
  « Microsoft Visual C++ Redistributable » x64.
* Les modèles sont dans `core/hand_tracking/models/` (aucun téléchargement pendant la
  démo). S'ils manquent, ils sont téléchargés automatiquement au premier lancement.
* Les modèles sont passés à MediaPipe en mémoire (et non par leur chemin) : un dossier avec
  des accents (« Bureau\Projet é ») ne pose pas de problème.

### Commandes

| Commande | Rôle |
|---|---|
| `python tools\hand_demo.py` | démo temps réel (webcam 0, 1280x720) |
| `python tools\hand_demo.py --source 1 --width 640 --height 480` | autre caméra / résolution |
| `python tools\hand_demo.py --source video.mp4` | rejouer une vidéo |
| `python tools\hand_demo.py --log run.jsonl` | enregistrer chaque résultat en JSON |
| `python tools\hand_record.py --list` | scénarios du protocole de test |
| `python tools\hand_record.py --scenario face_only` | enregistrer un clip annoté |
| `python tools\hand_label.py recordings\...\clip.mp4` | vérifier / corriger les annotations |
| `python tools\hand_evaluate.py` | calculer les métriques sur tous les clips |
| `python tools\hand_samples.py --size-test --hfov 70` | test sur photos + taille minimale détectable |
| `python -m unittest discover -s tests -v` | tests automatiques |

Touches de la démo : `q`/Échap quitter, espace pause, `l` landmarks, `b` boîtes, `f` visages,
`t` trajectoire, `c` amélioration faible lumière, `s` capture d'écran, `r` enregistrer la vidéo.

Affichage de la démo : état HAND DETECTED / NO HAND, FPS, temps du modèle et temps total,
nombre de mains / visages / rejets, geste stabilisé et geste brut, confiance, état des doigts
(`T+ I+ M- R- P-`), position X, Y de la paume et de l'index, score et taille de la main,
squelette (doigts ouverts en couleur, fermés en gris, indécis entourés de jaune), boîte
colorée selon le geste, croix = centre de paume lissé, cercle violet = index lissé, petit
point rouge = index brut (on voit l'effet du lissage), trajectoire de l'index.

---

## 9. Ce qui a été testé, et ce qu'il reste à mesurer

Testé dans l'environnement de développement (sans caméra) :

* 23 tests automatiques (`tests/test_hand_tracking.py`), tous réussis :
  * classification des 8 poses d'un squelette 3D synthétique (OPEN, CLOSED, POINTING avec
    et sans pouce, V, pouce seul, 3 doigts, auriculaire seul), sous **50 orientations 3D
    aléatoires** par pose, à 3 tailles de main, et avec un bruit de 3 mm sur les points ;
  * main trop petite → UNKNOWN ; doigt hors de l'image → pas de OPEN affirmé ;
  * rejet d'un squelette aux proportions impossibles ;
  * filtre One-Euro (réduction de la gigue, suivi d'un mouvement rapide), vote du geste
    (image fausse isolée ignorée, vrai changement en ≤ 3 images, maintien puis UNKNOWN) ;
  * suivi : confirmation, maintien, suppression, deux mains qui gardent leur identité ;
  * métriques (precision, recall, FPR, matrice de confusion, latence) sur des cas connus ;
  * pipeline complet MediaPipe sur 6 photos réelles : index pointé → POINTING ; pouce
    levé, pouce baissé (main devant le visage), V → PARTIAL ; deux mains → 2 mains ;
    **visage seul (portrait recadré) → NO HAND**.
* Démo, enregistreur et évaluateur exécutés de bout en bout sur une vidéo construite à partir
  de ces photos, intégration dans l'application testée (bascule couleur de peau ↔ landmarks,
  retour automatique si MediaPipe est absent).

**Non mesuré ici (pas de caméra)** : précision réelle, distance maximale, comportement en
faible lumière, gant, fond couleur peau, FPS sur votre PC. Ces mesures se font avec le
protocole `docs/HAND_TEST_PROTOCOL.md` ; aucun chiffre n'a été inventé.

Indication obtenue sur photos réduites (`hand_samples.py --size-test`), à confirmer par la
mesure réelle : la main reste détectée jusqu'à une paume d'environ 31-35 pixels sur 3 des
photos (76 px sur la photo floue « victory »). Avec une image de 1280 px de large et un champ
de vision horizontal de 70°, cela correspondrait à environ 2.3-2.6 m ; en 640x480 la
distance serait environ divisée par deux. C'est pour cela que la résolution par défaut est
1280x720.

---

## 10. Limites connues

* Très près (10-15 cm) : la main déborde de l'image ; le détecteur de paume a besoin de voir
  la paume, et les doigts coupés par le bord deviennent « indécis ».
* Loin : sous ~28 px de paume, le geste est volontairement UNKNOWN ; sous ~12 px, la main est
  ignorée. La distance limite dépend de la résolution et de l'objectif de la caméra.
* Un poing vu exactement de profil, ou des doigts cachés par l'autre main, peuvent donner
  UNKNOWN ou PARTIAL : le modèle doit deviner des points invisibles.
* La latéralité (Left/Right) n'est fiable qu'avec l'image en miroir et la paume ou le dos bien
  visible.
* Flou de mouvement très fort (mouvement rapide en faible lumière, temps d'exposition long) :
  la main peut être perdue quelques images ; le maintien de 6 images masque les pertes courtes.
* `use_gpu` est désactivé par défaut : le délégué GPU de MediaPipe n'est en général pas
  disponible sous Windows. S'il échoue, le module repasse automatiquement sur le CPU.
