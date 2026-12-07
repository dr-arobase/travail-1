"""
Tests de la porte magique (itération 3).

Vérifie, dans l'ordre :
    1. l'environnement Python (venv) et ses librairies
    2. MediaPipe (avec le correctif des accents) et la librairie quickHand
    3. la reconnaissance des 9 gestes (mains simulées)
    4. la validation des gestes (maintien de 0,7 s)
   4b. itération 4 : reconnaissance faciale (FaceNet, scikit-learn, pandas)
       et décisions (ouvrir, refuser, attendre)
    5. la caméra et la détection des mains en direct
    6. l'Arduino : chaque commande série et la réponse réelle de la carte
    7. les deux objets ALIOT : connexion, écriture et relecture dans leur projet

Utilisation (fermer d'abord la porte et le Moniteur série, ils occupent le port) :
    .\\venv\\Scripts\\python.exe tester_tout.py      (depuis le dossier « porte magique »)
Sans matériel, pendant que la porte tourne (tests 1 à 4 seulement) : ajouter --logiciel
"""

import os
import sys
import time

for flux in (sys.stdout, sys.stderr):
    try:
        flux.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

os.chdir(os.path.dirname(os.path.abspath(__file__)))

resultats = []   # (partie, test, réussi, détail)


def verifier(partie, test, condition, detail=""):
    resultats.append((partie, test, bool(condition), detail))
    print(f"  {'OK   ' if condition else 'ECHEC'} {test}" + (f"  ({detail})" if detail else ""))
    return bool(condition)


def titre(texte):
    print(f"\n=== {texte} ===")


def bilan():
    titre("Bilan")
    reussis = sum(1 for r in resultats if r[2])
    print(f"{reussis} / {len(resultats)} tests réussis")
    for partie, test, ok, detail in resultats:
        if not ok:
            print(f"  ÉCHEC - {partie} : {test}" + (f" ({detail})" if detail else ""))
    sys.exit(0 if reussis == len(resultats) else 1)


# ---------------------------------------------------------------------------
titre("1. Environnement Python")
verifier("Environnement", "Python 3.12 (compatible MediaPipe)",
         sys.version_info[:2] == (3, 12), sys.version.split()[0])
verifier("Environnement", "Python du venv de « porte magique »",
         os.path.normcase(os.path.join("porte magique", "venv")) in os.path.normcase(sys.prefix), sys.prefix)

librairies = {}
for nom in ("mediapipe", "cv2", "numpy", "serial", "aliot"):
    try:
        module = __import__(nom)
        librairies[nom] = getattr(module, "__version__", "ok")
        verifier("Environnement", f"import {nom}", True, librairies[nom])
    except Exception as erreur:
        verifier("Environnement", f"import {nom}", False, str(erreur))

# ---------------------------------------------------------------------------
titre("2. MediaPipe et quickHand")
import cv2
import numpy as np

import iteration3_gestes as g
import porte_utils
import tableau_aliot
from reglage_servo import lire_angles_du_code

# Angles du servo tels qu'écrits dans porte_magique.ino (réglés avec reglage_servo.py)
ANGLE_FERME, ANGLE_OUVERT = lire_angles_du_code()

try:
    g.corriger_chemin_mediapipe()
    detecteur = g.HandDetector(detectionCon=0.7, maxHands=2)
    verifier("MediaPipe", "Création du détecteur de mains (chemin avec accents)", True)
except Exception as erreur:
    detecteur = None
    verifier("MediaPipe", "Création du détecteur de mains (chemin avec accents)", False, str(erreur))

if detecteur:
    mains = detecteur.findHands(np.zeros((480, 640, 3), np.uint8), draw=False, flipType=False)
    verifier("MediaPipe", "Image vide : aucune main détectée", mains == [])


# ---------------------------------------------------------------------------
titre("3. Reconnaissance des gestes (mains simulées)")


def main_simulee(doigts, pouce=None):
    """Points MediaPipe (id, x, y) d'une main, poignet en bas."""
    points = [[0, 320, 400]]
    if pouce == "haut":
        pouce_xy = [(300, 360), (290, 320), (285, 280), (282, 230)]
    elif pouce == "bas":
        pouce_xy = [(300, 420), (290, 450), (285, 480), (282, 520)]
    elif doigts[0]:
        pouce_xy = [(290, 380), (260, 360), (235, 345), (210, 330)]
    else:
        pouce_xy = [(290, 380), (300, 350), (320, 345), (340, 350)]
    points += [[i + 1, x, y] for i, (x, y) in enumerate(pouce_xy)]
    for f, x in enumerate([300, 320, 340, 360]):
        if pouce:
            ys = [330, 320, 335, 345]          # poing de côté
        elif doigts[f + 1]:
            ys = [330, 290, 260, 230]          # doigt tendu
        else:
            ys = [330, 310, 330, 350]          # doigt replié
        points += [[5 + 4 * f + k, x, ys[k]] for k in range(4)]
    xs = [p[1] for p in points]
    ys = [p[2] for p in points]
    return {"lmList": points, "bbox": (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)),
            "type": "Right", "center": (0, 0)}


if detecteur:
    cas = [
        ("Main ouverte", [main_simulee([1, 1, 1, 1, 1])], "MAIN_OUVERTE"),
        ("Poing", [main_simulee([0, 0, 0, 0, 0])], "POING"),
        ("1 doigt", [main_simulee([0, 1, 0, 0, 0])], "UN"),
        ("2 doigts", [main_simulee([0, 1, 1, 0, 0])], "DEUX"),
        ("3 doigts", [main_simulee([0, 1, 1, 1, 0])], "TROIS"),
        ("4 doigts", [main_simulee([0, 1, 1, 1, 1])], "QUATRE"),
        ("Pouce levé", [main_simulee([1, 0, 0, 0, 0], "haut")], "POUCE_HAUT"),
        ("Pouce baissé", [main_simulee([1, 0, 0, 0, 0], "bas")], "POUCE_BAS"),
        ("Deux mains ouvertes", [main_simulee([1] * 5), main_simulee([1] * 5)], "FETE"),
        ("Aucune main", [], None),
        ("Auriculaire seul (ambigu, ignoré)", [main_simulee([0, 0, 0, 0, 1])], None),
    ]
    for nom, mains, attendu in cas:
        obtenu = g.reconnaitre_geste(detecteur, mains)
        verifier("Gestes", nom, obtenu == attendu, f"obtenu {obtenu}")
    verifier("Gestes", "Chaque geste a une action", set(g.ACTIONS) == set(g.NOMS_GESTES))

# ---------------------------------------------------------------------------
titre("4. Validation des gestes (maintien)")
s = g.StabilisateurGeste()
verifier("Validation", "Geste tout juste apparu : pas d'action", s.mettre_a_jour("POING") is None)
time.sleep(g.MAINTIEN_S + 0.1)
verifier("Validation", f"Geste tenu {g.MAINTIEN_S} s : action déclenchée", s.mettre_a_jour("POING") == "POING")
verifier("Validation", "Geste toujours tenu : pas de 2e déclenchement", s.mettre_a_jour("POING") is None)
s.mettre_a_jour("UN")
time.sleep(g.MAINTIEN_S + 0.1)
verifier("Validation", "Changement de geste trop vite (< 1 s) : bloqué", s.mettre_a_jour("UN") is None)
time.sleep(g.DELAI_ENTRE_ACTIONS)
verifier("Validation", "Après le délai : le nouveau geste passe", s.mettre_a_jour("UN") == "UN")

# ---------------------------------------------------------------------------
titre("4b. Itération 4 : reconnaissance faciale")
import shutil
import tempfile
from pathlib import Path

import iteration4_visage as v
import reconnaissance

for nom in ("torch", "facenet_pytorch", "sklearn", "pandas"):
    try:
        verifier("Visages", f"import {nom}", True, getattr(__import__(nom), "__version__", "ok"))
    except Exception as erreur:
        verifier("Visages", f"import {nom}", False, str(erreur))

# Validation croisée : on inscrit Junior avec 29 photos sur 30, puis on lui
# montre la 30e, qu'il n'a jamais vue.
photos_junior = sorted((reconnaissance.DOSSIER_VISAGES / "Junior").glob("*.jpg"))
verifier("Visages", "Photos d'inscription de Junior", len(photos_junior) >= 10, f"{len(photos_junior)} photos")
try:
    dossier_test = Path(tempfile.mkdtemp())
    (dossier_test / "Junior").mkdir()
    for photo in photos_junior[:-1]:
        shutil.copy(photo, dossier_test / "Junior" / photo.name)
    r = reconnaissance.ReconnaisseurVisages(dossier=dossier_test)
    verifier("Visages", "FaceNet chargé et entraîné (scikit-learn)", r.classifieur is not None,
             f"{len(r.manifeste)} photos dans le manifeste pandas")
    verifier("Visages", "Manifeste pandas : photos par personne", r.personnes() == {"Junior": len(photos_junior) - 1})
    nom, distance = r.identifier(reconnaissance.lire_image(photos_junior[-1]))
    verifier("Visages", "Photo jamais vue de Junior : reconnue", nom == "Junior", f"distance {distance:.3f}")
    bruit = np.random.default_rng(0).integers(0, 255, (160, 160, 3), dtype=np.uint8)
    nom, distance = r.identifier(bruit)
    verifier("Visages", "Image de bruit : inconnue", nom is None, f"distance {distance:.3f}")
    shutil.rmtree(dossier_test, ignore_errors=True)
except Exception as erreur:
    verifier("Visages", "Reconnaissance faciale", False, str(erreur))

# Décisions : ouvrir, refuser ou attendre
junior = [(0, 0, 100, 100, "Junior", 0.2)]
inconnu = [(0, 0, 100, 100, None, 0.8)]
d = v.Decideur()
decisions = [d.mettre_a_jour(junior) for _ in range(v.IMAGES_CONSECUTIVES)]
verifier("Visages", f"Junior reconnu {v.IMAGES_CONSECUTIVES} images de suite : porte ouverte",
         decisions[-1] == ("AUTORISE", "Junior") and decisions[:-1] == [None] * (v.IMAGES_CONSECUTIVES - 1))
verifier("Visages", "Junior toujours devant : pas de 2e ouverture", d.mettre_a_jour(junior) is None)
d = v.Decideur()
verifier("Visages", "Inconnu qui arrive : on attend", d.mettre_a_jour(inconnu) is None)
d.debut_inconnu -= v.DUREE_INCONNU_S
verifier("Visages", f"Inconnu pendant {v.DUREE_INCONNU_S:.0f} s : accès refusé", d.mettre_a_jour(inconnu) == ("REFUSE", None))
d = v.Decideur()
d.mettre_a_jour(inconnu)
d.debut_inconnu -= v.DUREE_INCONNU_S
verifier("Visages", "Inconnu + personne autorisée : pas de refus", d.mettre_a_jour(inconnu + junior) is None)
d = v.Decideur()
suite = [d.mettre_a_jour(junior), d.mettre_a_jour([]), d.mettre_a_jour(junior), d.mettre_a_jour(junior)]
verifier("Visages", "Une image sans visage (détection ratée) ne remet pas le compteur à zéro",
         suite == [None, None, None, ("AUTORISE", "Junior")])

# Le visage n'est jugé que quand l'Arduino le demande (quelqu'un à moins de 40 cm)
originaux = {nom: getattr(porte_utils, nom) for nom in ("est_connecte", "get_etat", "get_actif", "get_distance")}
cas = [
    # (connecté, état, système ON, distance, demande reçue il y a (s), jugé ?, description)
    (False, "VEILLE", True, None, 99, True, "pas d'Arduino : on juge toujours"),
    (True, "RECONNAISSANCE", True, 30, 99, True, "Arduino en RECONNAISSANCE"),
    (True, "VEILLE", True, 30, 0.2, True, "EVT:VISAGE_DEMANDE reçu à l'instant"),
    (True, "VEILLE", True, 200, 99, False, "personne devant la porte"),
    (True, "OUVERTE", True, 10, 99, False, "porte déjà ouverte"),
    (True, "VEILLE", False, 30, 99, True, "porte verrouillée + quelqu'un proche"),
    (True, "VEILLE", False, 200, 99, False, "porte verrouillée, personne"),
]
for connecte, etat, actif, distance, il_y_a, attendu, description in cas:
    porte_utils.est_connecte = lambda c=connecte: c
    porte_utils.get_etat = lambda e=etat: e
    porte_utils.get_actif = lambda a=actif: a
    porte_utils.get_distance = lambda d=distance: d
    verifier("Visages", f"Visage {'jugé' if attendu else 'ignoré'} : {description}",
             v.visage_demande(time.time() - il_y_a) == attendu)
for nom, fonction in originaux.items():
    setattr(porte_utils, nom, fonction)

# Tableau de bord : une action LED renvoyée en boucle ne bloque pas les LED
verifier("ALIOT", "Action LED isolée : acceptée", tableau_aliot.pas_en_rafale("test_led"))
verifier("ALIOT", "Même action 1 s plus tard (boucle) : ignorée", not tableau_aliot.pas_en_rafale("test_led"))
tableau_aliot._derniere_action["test_led"] -= tableau_aliot.ANTI_RAFALE_S + 1
verifier("ALIOT", "Même action après une pause : acceptée", tableau_aliot.pas_en_rafale("test_led"))

# Option --logiciel : seulement les tests 1 à 4 (sans caméra, Arduino ni ALIOT),
# par exemple pendant que la porte tourne déjà.
if "--logiciel" in sys.argv:
    print("\n(--logiciel : caméra, Arduino et ALIOT non testés)")
    bilan()

# ---------------------------------------------------------------------------
titre("5. Caméra et détection en direct")
camera = None
try:
    camera = g.Camera()
    verifier("Caméra", "Ouverture de la caméra", True, camera.nom)
except Exception as erreur:
    verifier("Caméra", "Ouverture de la caméra", False, str(erreur))

if camera and detecteur:
    debut, images = time.time(), 0
    while time.time() - debut < 3:
        image = camera.lire()
        if image is None:
            continue
        mains, _ = detecteur.findHands(cv2.flip(image, 1), draw=True, flipType=False)
        images += 1
    fps = images / (time.time() - debut)
    verifier("Caméra", "Lecture d'images", images > 0, f"{images} images")
    verifier("Caméra", "Vitesse suffisante (> 8 images/s)", fps > 8, f"{fps:.1f} images/s")
    panneau = g.dessiner_panneau(cv2.flip(image, 1), None, g.StabilisateurGeste(), "", fps)
    verifier("Caméra", "Dessin du panneau d'affichage", panneau.shape[1] == image.shape[1] + 300)
    camera.fermer()

# ---------------------------------------------------------------------------
titre("6. Arduino (commandes réelles)")


def attendre(condition, delai=4.0):
    fin = time.time() + delai
    while time.time() < fin:
        if condition():
            return True
        time.sleep(0.1)
    return False


if verifier("Arduino", "Connexion série", attendre(porte_utils.est_connecte, 8)):
    verifier("Arduino", "Réception de l'état (STATUS)", attendre(lambda: porte_utils.get_distance() is not None))
    verifier("Arduino", "Ultrason : distance lue", porte_utils.get_distance() not in (None,),
             f"{porte_utils.get_distance()} cm")

    porte_utils.set_systeme(False)
    attendre(lambda: not porte_utils.get_actif())
    verifier("Arduino", "Système OFF : LED éteintes",
             attendre(lambda: not porte_utils.get_led_rouge() and not porte_utils.get_led_verte()))
    verifier("Arduino", "Système OFF : LCD « Systeme OFF »",
             attendre(lambda: (porte_utils.get_lcd() or ("", ""))[1] == "Systeme OFF"))

    porte_utils.set_systeme(True)
    verifier("Arduino", "Système ON (pouce levé / bouton)", attendre(porte_utils.get_actif))
    verifier("Arduino", "Système ON : LED rouge (porte fermée)", attendre(porte_utils.get_led_rouge))

    porte_utils.regler_led_verte(True)
    verifier("Arduino", "LED verte manuelle (2 doigts)",
             attendre(lambda: porte_utils.get_led_verte() and not porte_utils.get_led_rouge()))
    porte_utils.regler_led_rouge(True)
    verifier("Arduino", "LED rouge manuelle (1 doigt)",
             attendre(lambda: porte_utils.get_led_rouge() and not porte_utils.get_led_verte()))
    porte_utils.eteindre_leds()
    verifier("Arduino", "LED éteintes", attendre(lambda: not porte_utils.get_led_rouge() and not porte_utils.get_led_verte()))
    porte_utils.leds_automatiques()
    verifier("Arduino", "LED automatiques (4 doigts)", attendre(porte_utils.get_led_rouge))

    porte_utils.ouverture_automatique(False)
    verifier("Arduino", "Itération 4 : l'ultrason n'ouvre plus la porte seul (AUTO:OFF)",
             attendre(lambda: porte_utils.get_ouverture_automatique() is False))
    verifier("Arduino", "Mode visage : LCD « Porte magique / Approchez-vous »",
             attendre(lambda: porte_utils.get_lcd() == ("Porte magique", "Approchez-vous")),
             f"LCD {porte_utils.get_lcd()}")
    porte_utils.ouverture_automatique(True)
    verifier("Arduino", "Ouverture automatique par l'ultrason rétablie (AUTO:ON)",
             attendre(lambda: porte_utils.get_ouverture_automatique() is True))

    porte_utils.afficher_lcd("Test LCD", "Bonjour")
    verifier("Arduino", "Message sur le LCD", attendre(lambda: porte_utils.get_lcd() == ("Test LCD", "Bonjour")))

    porte_utils.get_evenements()
    porte_utils.activer_buzzer(True)
    verifier("Arduino", "Buzzer activé", attendre(lambda: "BUZZER_ON" in porte_utils.get_evenements()))
    porte_utils.buzzer(0)
    porte_utils.activer_buzzer(False)
    verifier("Arduino", "Buzzer désactivé", attendre(lambda: "BUZZER_OFF" in porte_utils.get_evenements()))

    porte_utils.ouvrir("Test")
    verifier("Arduino", "Ouvrir la porte (main ouverte)",
             attendre(lambda: porte_utils.get_etat() == "OUVERTE" and porte_utils.get_led_verte()))
    verifier("Arduino", f"Servo (broche 9) : la porte s'ouvre ({ANGLE_OUVERT}°)",
             attendre(lambda: porte_utils.get_angle() == ANGLE_OUVERT, 5), f"{porte_utils.get_angle()}°")
    porte_utils.fermer()
    verifier("Arduino", "Fermer la porte (poing)",
             attendre(lambda: porte_utils.get_etat() != "OUVERTE" and porte_utils.get_led_rouge()))

    # Main ouverte alors que la porte est verrouillée (système OFF) : accès refusé
    porte_utils.set_systeme(False)
    attendre(lambda: not porte_utils.get_actif())
    g.action_ouvrir()
    verifier("Arduino", "Porte verrouillée + main ouverte : accès refusé",
             porte_utils.get_lcd() == ("Acces refuse", "Porte verrouill.") and porte_utils.get_etat() != "OUVERTE",
             f"LCD {porte_utils.get_lcd()}")
    verifier("Arduino", f"Accès refusé : la porte reste fermée (servo à {ANGLE_FERME}°)",
             attendre(lambda: porte_utils.get_angle() == ANGLE_FERME, 3), f"{porte_utils.get_angle()}°")

# ---------------------------------------------------------------------------
titre("7. Objets ALIOT (projets ALIVEcode)")
tableau_aliot.demarrer()
fin = time.time() + 20
while time.time() < fin and len(tableau_aliot.objets_connectes()) < len(tableau_aliot.objets):
    time.sleep(0.5)

for objet in tableau_aliot.objets:
    nom = objet.name
    if not verifier("ALIOT", f"{nom} : connecté à ALIVEcode", objet.connected_to_alivecode):
        continue
    valeur = int(time.time())
    objet.update_doc({"/doc/test_connexion": valeur})
    # Le serveur ALIVEcode met parfois quelques secondes à enregistrer
    for _ in range(6):
        time.sleep(1)
        relu = objet.get_doc("/doc/test_connexion")
        if relu == valeur:
            break
    verifier("ALIOT", f"{nom} : relié à un projet (écriture puis relecture du document)",
             relu == valeur, f"relu {relu}")

for objet in tableau_aliot.objets:
    objet.stop()

bilan()
