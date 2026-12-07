# Porte magique

Une porte connectée : un Arduino gère les capteurs et les actionneurs, et un
Raspberry Pi (ou un PC) la contrôle par le port série (9600 bauds).

- **Itération 2** : tableau de bord ALIOT (`iteration2.py`).
- **Itération 3** : contrôle de la porte avec les gestes de la main grâce à MediaPipe (`iteration3_gestes.py`).
- **Itération 4** : la porte reconnaît les visages autorisés (FaceNet + scikit-learn + pandas, `iteration4_visage.py`).

## Fichiers

| Fichier | Rôle |
|---|---|
| [porte_magique/porte_magique.ino](porte_magique/porte_magique.ino) | Code Arduino (itérations 2 et 3) |
| [porte_utils.py](porte_utils.py) | Communication série avec l'Arduino, utilisée par tous les programmes Python |
| [quickHand.py](quickHand.py) | Librairie de détection des mains créée en classe |
| [iteration3_gestes.py](iteration3_gestes.py) | **Itération 3** : les gestes contrôlent la porte |
| [iteration4_visage.py](iteration4_visage.py) | **Itération 4** : la reconnaissance faciale ouvre la porte |
| [reconnaissance.py](reconnaissance.py) | Itération 4 : FaceNet (PyTorch) + KNN (scikit-learn) + manifeste (pandas), travail d'Ernst Junior |
| [enregistrer_visage.py](enregistrer_visage.py) | Itération 4 : ajoute une personne autorisée (30 photos de son visage) |
| [visages/](visages/) | Photos des personnes autorisées, un dossier par personne |
| [camera.py](camera.py) | Caméra du Pi ou webcam, partagée par les itérations 3 et 4 |
| [reglage_servo.py](reglage_servo.py) / [reglage_servo.bat](reglage_servo.bat) | Petite fenêtre pour trouver les angles du servo (porte fermée / ouverte) avec + et -, puis les écrire dans le code Arduino |
| [tableau_aliot.py](tableau_aliot.py) | Itération 3 : envoie le geste et l'état de la porte aux 2 objets ALIOT (`rasp_door` et `porte_magique`) |
| [tester_tout.py](tester_tout.py) | Teste tout : environnement, MediaPipe, gestes, caméra, Arduino (avec le servo), objets ALIOT |
| [iteration2.py](iteration2.py) | Itération 2 : tableau de bord ALIOT |
| [log.py](log.py) | Itération 2 : version simplifiée pour ALIOT |
| [config.ini](config.ini) | Identifiants des objets ALIOT |
| [requirements.txt](requirements.txt) | Librairies Python à installer |
| [demarrer.bat](demarrer.bat) / [demarrer_visage.bat](demarrer_visage.bat) | Double-clic : lance l'itération 3 (gestes) / l'itération 4 (visages) |
| [demarrer.ps1](demarrer.ps1) | Active l'environnement et lance le programme demandé |
| `venv/` | Environnement Python (MediaPipe, OpenCV, PyTorch, scikit-learn, pandas, pyserial, aliot) |
| [video et photos/](video%20et%20photos/) | Vidéo de démonstration et photos du montage |

Tout le projet est dans ce dossier : il suffit de le copier pour le remettre.

## Montage (broches réelles)

| Composant | Broche Arduino |
|---|---|
| Ultrason HC-SR04 | TRIG **3**, ECHO **2** |
| Buzzer | **4** |
| LED rouge | **6** (+ résistance 220 Ω) |
| LED verte | **7** (+ résistance 220 Ω) |
| Servomoteur SG90 (ouvre la porte) | signal **9**, rouge au 5V, marron au GND |
| Bouton poussoir (ON / OFF) | une patte sur **8**, l'autre sur **A2** (A2 sert de GND dans le code) |
| Écran LCD 16x2 I2C | SDA **A4**, SCL **A5** |
| Caméra | Port CSI du Raspberry Pi, ou webcam USB |

## Itération 3 : les gestes

| Geste | Action sur la porte |
|---|---|
| Main ouverte (5 doigts) | Ouvre la porte : servo de 148° (fermée) à 52° (ouverte), LED verte, LCD « Porte ouverte », mélodie |
| Poing fermé | Ferme la porte |
| 1 doigt (index) | Allume la LED rouge |
| 2 doigts | Allume la LED verte |
| 3 doigts | Sonnette « ding-dong » avec le buzzer |
| 4 doigts | Les LED reviennent en mode automatique |
| Pouce levé | Active le système |
| Pouce baissé | Désactive le système |
| Deux mains ouvertes | Mode fête : les LED clignotent à tour de rôle, avec une mélodie |

**Accès refusé** : si la porte est verrouillée (système OFF, avec 👎 ou le bouton),
la main ouverte ne l'ouvre pas. Le servo reste à 148° (fermée), l'écran affiche « Acces refuse »,
la LED rouge clignote et le buzzer joue la mélodie de refus.

Fonctionnement :

1. La caméra filme la main, et `quickHand.py` (`findHands`, `fingersList`, `fingersUp`) trouve les doigts levés.
2. Un geste doit être tenu **0,7 seconde** pour être validé : la barre à l'écran se remplit. Il n'est déclenché qu'une fois tant que la main ne change pas de geste.
3. Le programme envoie la commande à l'Arduino par le port série (`porte_utils.py`).
4. La fenêtre affiche le geste détecté, la dernière action et l'état réel de l'Arduino (système, LED, distance, texte du LCD). L'écran LCD affiche aussi le geste.
5. Le geste, l'action et l'état de la porte sont publiés sur les tableaux de bord ALIVEcode (`/doc/geste`, `/doc/action_geste`, `/doc/etat`...). Les boutons des tableaux de bord de l'itération 2 marchent aussi pendant ce temps.

Amélioration de la librairie : `fingersList()` compare des **distances** au lieu
des coordonnées x et y. Le comptage des doigts marche donc même si la main est
penchée, et peu importe que ce soit la main gauche ou la main droite.

## Itération 4 : la reconnaissance faciale

Le code Arduino mélange la porte magique d'origine (version d'Ernst, faite pour
la reconnaissance faciale) et la version des itérations 2 et 3.

| Situation | Ce que fait la porte |
|---|---|
| Personne devant la porte | LCD « Porte magique / Approchez-vous », LED rouge (porte fermée) |
| Quelqu'un à moins de **40 cm** (ultrason) | L'Arduino passe en **RECONNAISSANCE** : LCD « Regardez la camera... », LED rouge qui clignote, bip, et il demande le visage au PC (`EVT:VISAGE_DEMANDE`) |
| Visage autorisé, reconnu 3 images de suite | S'ouvre : servo à 52°, LED verte, LCD « Porte ouverte / <nom> », mélodie, photo `photos/autorise_<nom>_...jpg` |
| Visage inconnu pendant 4 secondes | Accès refusé : LED rouge qui clignote, LCD « Acces refuse », son de refus, photo `photos/inconnu_...jpg` |
| Le PC ne répond pas en 8 s | L'Arduino refuse l'accès tout seul (sécurité) |
| Porte verrouillée (système OFF, bouton) | Personne n'entre, même autorisé : LCD « Acces refuse / Porte verrouill. » |

Sécurité : pendant l'itération 4, l'ultrason **n'ouvre plus la porte tout seul**
(commande `AUTO:OFF`) ; la porte **ne se referme pas sur quelqu'un** à moins de 15 cm ;
après une décision, il faut **reculer** (plus de 50 cm) pour réessayer. La LED de la
carte (broche 13) montre si le système est ON.

Comment ça marche (`reconnaissance.py`, travail d'Ernst Junior) :

1. **OpenCV** (détecteur de Haar) trouve les visages dans l'image.
2. **FaceNet** (réseau de neurones déjà entraîné, **PyTorch**) transforme chaque visage en un vecteur de 512 nombres. Deux photos de la même personne donnent des vecteurs proches.
3. **pandas** construit le manifeste des photos d'inscription (`visages/<nom>/*.jpg`) et compte les photos par personne.
4. **scikit-learn** (KNN, 1 voisin, distance cosinus) cherche la photo inscrite la plus proche. Au-dessus de 0,25, le visage est **inconnu** (seuil calibré avec de vraies photos, voir `SEUIL_DISTANCE`).

Une seule décision par personne : il faut qu'elle parte de la caméra (2 s) avant
une nouvelle décision, et il y a au moins 8 s entre deux décisions. Chaque décision
est notée dans `journal.csv` et envoyée aux tableaux de bord ALIOT.

**Ajouter une personne autorisée** (30 photos de son visage, depuis ce dossier) :

```powershell
.\venv\Scripts\python.exe enregistrer_visage.py Massyle
```

Puis touche **t** dans la fenêtre de l'itération 4 (ou relancer le programme).
Au premier lancement, FaceNet télécharge ses poids (environ 110 Mo) : il faut Internet une fois.

## Lancer le programme

**Sur le PC (Windows)** : double-cliquer sur `demarrer.bat`, ou dans PowerShell,
depuis ce dossier :

```powershell
.\demarrer.ps1
```

Ou à la main : activer l'environnement `venv`, puis lancer le programme :

```powershell
.\venv\Scripts\Activate.ps1
python iteration3_gestes.py
```

Sur un autre ordinateur, le dossier `venv` ne marche pas (il est lié à ce PC) :
le supprimer et le recréer avec Python 3.12 :

```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

**Sur le Raspberry Pi** :

```bash
sudo apt install python3-picamera2 python3-opencv
python3 -m venv --system-site-packages venv
source venv/bin/activate
pip install -r requirements.txt
python iteration3_gestes.py
```

Le port de l'Arduino est détecté automatiquement. Pour l'imposer :
`$env:PORTE_PORT = "COM6"` (Windows) ou `export PORTE_PORT=/dev/ttyACM0` (Pi).

**Avant de lancer** : fermer le Moniteur série d'Arduino IDE (sinon le port est
occupé) et toute autre application qui utilise la caméra.

## Tester tout le projet

Fermer d'abord la porte et le Moniteur série, puis, depuis ce dossier :

```powershell
.\venv\Scripts\python.exe tester_tout.py
```

Les tests : environnement, MediaPipe, les 9 gestes, la validation des gestes,
la caméra, chaque commande de l'Arduino (avec la réponse réelle de la carte) et la
connexion des 2 objets ALIOT à leur projet. Avec `--logiciel`, seulement les tests sans matériel.

## Limites observées (tests en conditions réelles)

### Ce qui a été mesuré

| Test | Résultat |
|---|---|
| Les 9 gestes avec une vraie main (webcam du PC) | Tous reconnus et suivis de la bonne action (journal du programme) |
| Vitesse de la détection (webcam du PC) | **27,8 images par seconde** |
| Temps de réaction | Environ **0,7 s** (le geste doit être tenu) + 0,1 s pour l'Arduino |
| Servo | Passe de 148° (fermée) à 52° (ouverte) en environ **1,4 s** (angles réglés avec `reglage_servo.py`) |
| Commandes Arduino (LED, LCD, buzzer, servo, système ON/OFF) | Toutes vérifiées avec la réponse réelle de la carte (`tester_tout.py` : 53 / 53) |
| Tableaux de bord ALIOT | Les 2 objets (`porte_magique`, `rasp_door`) connectés et reliés à leur projet |

### Limites

- **Éclairage** : MediaPipe a besoin de voir la main. En contre-jour (fenêtre derrière la personne) ou dans une pièce sombre, la main est mal ou pas détectée.
- **Distance** : plus la main est loin, plus elle est petite à l'image et plus le comptage des doigts se trompe. Il faut rester assez près de la caméra.
- **Fausses détections** : une main qui passe vite devant la caméra ne déclenche rien grâce au maintien de 0,7 s. Un geste ambigu (auriculaire seul, pouce sur le côté) est volontairement ignoré.
- **Pouce levé / baissé** : il faut garder les 4 autres doigts bien pliés, sinon le geste est compté comme « 1 doigt » ou ignoré.
- **Deux personnes** : si 2 mains sont visibles sans être toutes les deux ouvertes, seule la main la plus proche (la plus grande à l'image) est utilisée.
- **Matériel** : le bouton faisait de faux appuis au démarrage de la carte (corrigé dans le code), et un bouton à 4 pattes mal tourné reste « appuyé » en permanence. Le servo alimenté par le 5V de l'Arduino peut faire redémarrer la carte : mieux vaut l'alimenter à part.
- **Port série** : un seul programme peut utiliser l'Arduino à la fois. Si le Moniteur série est ouvert, la porte attend et se reconnecte toute seule dès que le port est libre.
- **Raspberry Pi** : le programme prend en charge la caméra du Pi (picamera2), mais les tests ont été faits sur PC. Sur le Pi, la détection sera plus lente qu'avec un PC.

## Itération 2 : ALIOT

Installer `aliot-py` et `pyserial`, puis lancer `iteration2.py`. Les identifiants
des objets sont dans [config.ini](config.ini). La variable `PORTE_OBJET` choisit l'objet :
`rasp_door` (Raspberry Pi, par défaut) ou `porte_magique`.
