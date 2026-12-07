"""
Itération 4 : Porte magique contrôlée par reconnaissance faciale

La caméra filme les personnes devant la porte. reconnaissance.py (FaceNet en
PyTorch + scikit-learn + pandas, travail d'Ernst Junior) reconnaît les visages
inscrits dans visages/<nom>/, puis le programme envoie la commande à l'Arduino
par le port série (porte_utils.py, même protocole qu'aux itérations 2 et 3).

Le programme met l'Arduino en mode visage (AUTO:OFF), puis :

    Personne devant la porte            -> LCD « Porte magique / Approchez-vous »
    Quelqu'un à moins de 40 cm (ultrason)
        -> l'Arduino passe en RECONNAISSANCE : LCD « Regardez la camera... »,
           LED rouge qui clignote, et il demande le visage (EVT:VISAGE_DEMANDE).
           Le PC fait un bip et analyse le visage.
    Visage autorisé (reconnu 3 images de suite)
        -> la porte s'ouvre : servo à 52°, LED verte, LCD « Porte ouverte / <nom> »,
           mélodie, photo dans photos/autorise_<nom>_...jpg
    Visage inconnu pendant 4 secondes
        -> accès refusé : LED rouge qui clignote, LCD « Acces refuse »,
           son de refus, photo dans photos/inconnu_...jpg
    Porte verrouillée (système OFF, bouton) -> personne n'entre, même autorisé

Le visage n'est jugé que quand l'Arduino le demande (pas un visage au fond de
la pièce), et l'ultrason n'ouvre plus la porte tout seul : sans visage reconnu,
personne n'entre. Si le PC ne répond pas en 8 s, l'Arduino refuse l'accès.
Après une décision, il faut reculer pour réessayer.

Chaque décision est notée dans journal.csv et envoyée aux tableaux de bord ALIOT.
Pour ajouter une personne : enregistrer_visage.py <nom>, puis touche t.

Touches : q ou Échap = quitter, t = réentraîner (après avoir ajouté des photos).
"""

import csv
import queue
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import cv2

import porte_utils
import tableau_aliot
from camera import Camera, ecrire_image
from reconnaissance import ReconnaisseurVisages


# ---------- Réglages ----------
IMAGES_CONSECUTIVES = 3     # images de suite où la même personne doit être reconnue
DUREE_INCONNU_S = 4.0       # temps devant la caméra avant de refuser un inconnu
DELAI_REOUVERTURE_S = 8.0   # pas de nouvelle décision avant ce délai
OUBLI_S = 2.0               # plus de visage pendant 2 s : la personne est partie
DISTANCE_APPROCHE_CM = 40   # comme DIST_RECONNAISSANCE_CM dans porte_magique.ino
FENETRE = "Porte magique - visages"

DOSSIER = Path(__file__).resolve().parent
DOSSIER_PHOTOS = DOSSIER / "photos"
FICHIER_JOURNAL = DOSSIER / "journal.csv"

# Couleurs (B, G, R)
VIOLET = (220, 90, 180)
VERT = (60, 200, 60)
ROUGE = (60, 60, 230)
BLANC = (240, 240, 240)
GRIS = (160, 160, 160)
JAUNE = (0, 210, 240)
FOND = (35, 30, 45)


def en_ascii(texte):
    """Le LCD n'affiche pas les accents : « Émilie » -> « Emilie »."""
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()


# ---------- Décision : ouvrir, refuser ou attendre ----------
class Decideur:
    """Transforme les visages vus image par image en une décision.
    Une seule décision par personne : il faut qu'elle parte (OUBLI_S)
    avant qu'une nouvelle décision soit prise."""

    def __init__(self):
        self.compteurs = {}          # nom -> nb d'images de suite où il est reconnu
        self.debut_inconnu = None    # depuis quand un inconnu est devant la porte
        self.dernier_visage = 0.0
        self.derniere_decision = 0.0
        self.decision_prise = False

    def mettre_a_jour(self, visages):
        """Retourne ("AUTORISE", nom), ("REFUSE", None) ou None."""
        maintenant = time.time()
        if not visages:
            if maintenant - self.dernier_visage > OUBLI_S:   # la personne est partie
                self.compteurs = {}
                self.debut_inconnu = None
                self.decision_prise = False
            return None
        self.dernier_visage = maintenant

        if self.decision_prise or maintenant - self.derniere_decision < DELAI_REOUVERTURE_S:
            return None

        noms = {nom for (*_, nom, _) in visages if nom is not None}
        # Seules les personnes reconnues sur CETTE image gardent leur compteur
        self.compteurs = {nom: self.compteurs.get(nom, 0) + 1 for nom in noms}
        for nom, compte in self.compteurs.items():
            if compte >= IMAGES_CONSECUTIVES:
                return self._decider(("AUTORISE", nom), maintenant)

        if noms:                      # une personne autorisée est là : pas de refus
            self.debut_inconnu = None
        else:
            if self.debut_inconnu is None:
                self.debut_inconnu = maintenant
            if maintenant - self.debut_inconnu >= DUREE_INCONNU_S:
                return self._decider(("REFUSE", None), maintenant)
        return None

    def _decider(self, decision, maintenant):
        self.decision_prise = True
        self.derniere_decision = maintenant
        self.compteurs = {}
        self.debut_inconnu = None
        return decision

    def progression(self):
        """(texte, avance entre 0 et 1) pour la barre à l'écran."""
        if self.decision_prise:
            return "Decision prise", 1.0
        if self.compteurs:
            nom, compte = max(self.compteurs.items(), key=lambda paire: paire[1])
            return f"Reconnaissance : {en_ascii(nom)}", compte / IMAGES_CONSECUTIVES
        if self.debut_inconnu is not None:
            return "Visage inconnu...", (time.time() - self.debut_inconnu) / DUREE_INCONNU_S
        return "En attente d'un visage", 0.0


# ---------- Journal et photos ----------
def journaliser(evenement, nom="", distance=None, photo=""):
    nouveau = not FICHIER_JOURNAL.exists()
    with open(FICHIER_JOURNAL, "a", newline="", encoding="utf-8") as fichier:
        ecrivain = csv.writer(fichier)
        if nouveau:
            ecrivain.writerow(["horodatage", "evenement", "nom", "distance", "photo"])
        ecrivain.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), evenement, nom,
                           "" if distance is None else f"{distance:.3f}", photo])


def prendre_photo(image, prefixe):
    DOSSIER_PHOTOS.mkdir(exist_ok=True)
    nom = f"{prefixe}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
    ecrire_image(DOSSIER_PHOTOS / nom, image)
    return nom


# ---------- Actions sur l'Arduino ----------
# Les actions avec des pauses (mélodies) tournent dans un fil séparé pour que
# la vidéo ne gèle pas.
file_actions = queue.Queue()


def jouer_notes(notes, duree=0.15):
    porte_utils.activer_buzzer(True)
    for note in notes:
        porte_utils.buzzer(note)
        time.sleep(duree)
    porte_utils.buzzer(0)
    porte_utils.activer_buzzer(False)


def visage_demande(derniere_demande):
    """Faut-il juger le visage maintenant ?
    - l'Arduino le demande : quelqu'un à moins de 40 cm (état RECONNAISSANCE,
      ou EVT:VISAGE_DEMANDE reçu il y a moins d'une seconde) ;
    - porte verrouillée et quelqu'un de proche : pour lui dire que c'est fermé ;
    - pas d'Arduino : on juge toujours (pour essayer sans la porte)."""
    if not porte_utils.est_connecte():
        return True
    if porte_utils.get_etat() == "RECONNAISSANCE" or time.time() - derniere_demande < 1.0:
        return True
    distance = porte_utils.get_distance()
    return not porte_utils.get_actif() and distance is not None and distance <= DISTANCE_APPROCHE_CM


def bip_demande():
    """L'Arduino demande le visage : petit bip pour dire « regardez la caméra »."""
    jouer_notes([880], duree=0.1)


def porte_verrouillee(nom):
    """Système OFF : même une personne autorisée n'entre pas."""
    print(f"  -> porte verrouillée : accès refusé ({nom or 'inconnu'})")
    porte_utils.afficher_lcd("Acces refuse", "Porte verrouill.")
    jouer_notes([330, 220], duree=0.3)


def acces_autorise(nom, distance, image):
    if not porte_utils.get_actif():
        porte_verrouillee(nom)
        journaliser("REFUS_VERROUILLEE", nom, distance)
        tableau_aliot.signaler_geste(f"Visage : {nom}", "Acces refuse (porte verrouillee)")
        return
    photo = prendre_photo(image, f"autorise_{en_ascii(nom)}")
    porte_utils.leds_automatiques()
    porte_utils.ouvrir(en_ascii(nom)[:16])         # servo, LED verte, LCD « Porte ouverte / nom »
    jouer_notes([523, 659, 784, 1047])
    journaliser("ACCES_AUTORISE", nom, distance, photo)
    tableau_aliot.signaler_geste(f"Visage : {nom}", "Porte ouverte")
    print(f"Visage « {nom} » reconnu (distance {distance:.2f}) -> porte ouverte")


def acces_refuse(distance, image):
    photo = prendre_photo(image, "inconnu")
    journaliser("ACCES_REFUSE", "", distance, photo)
    tableau_aliot.signaler_geste("Visage inconnu", "Acces refuse")
    print("Visage inconnu -> accès refusé")
    if not porte_utils.get_actif():
        porte_verrouillee(None)
        return
    porte_utils.leds_automatiques()
    porte_utils.refuser()                          # LED rouge qui clignote, LCD « Acces refuse »
    jouer_notes([330, 220, 330, 220], duree=0.25)


def executer_actions():
    """Fil d'exécution : exécute les décisions une par une, dans l'ordre."""
    while True:
        fonction, arguments = file_actions.get()
        fonction(*arguments)


# ---------- Affichage ----------
def texte(image, contenu, position, couleur=BLANC, taille=0.55, epaisseur=1):
    cv2.putText(image, contenu, position, cv2.FONT_HERSHEY_SIMPLEX, taille, couleur, epaisseur)


def dessiner_visages(image, visages):
    for (x, y, l, h, nom, distance) in visages:
        couleur = VERT if nom else ROUGE
        etiquette = en_ascii(nom) if nom else "Inconnu"
        if distance is not None:
            etiquette += f" ({distance:.2f})"
        cv2.rectangle(image, (x, y), (x + l, y + h), couleur, 2)
        texte(image, etiquette, (x, max(20, y - 10)), couleur, 0.7, 2)


def dessiner_panneau(image, decideur, reconnaisseur, dernier_evenement, fps, demande=True):
    """Panneau à droite de la vidéo : reconnaissance, dernier événement, état de l'Arduino."""
    panneau = cv2.copyMakeBorder(image, 0, 0, 0, 300, cv2.BORDER_CONSTANT, value=FOND)
    x = image.shape[1] + 15
    y = 35
    texte(panneau, "PORTE MAGIQUE", (x, y), VIOLET, 0.75, 2)
    y += 22
    texte(panneau, "Reconnaissance faciale", (x, y), GRIS, 0.45)
    y += 35

    etat, avance = decideur.progression()
    if not demande:
        etat, avance = f"Approchez-vous (< {DISTANCE_APPROCHE_CM} cm)", 0.0
    texte(panneau, etat, (x, y), JAUNE, 0.55, 2)
    y += 15
    avance = min(1.0, max(0.0, avance))
    cv2.rectangle(panneau, (x, y), (x + 260, y + 10), GRIS, 1)
    cv2.rectangle(panneau, (x, y), (x + int(260 * avance), y + 10), VERT if avance >= 1 else JAUNE, -1)
    y += 38

    texte(panneau, "Dernier evenement :", (x, y), GRIS, 0.5)
    y += 26
    couleur = ROUGE if "refus" in dernier_evenement.lower() else VERT
    texte(panneau, dernier_evenement or "-", (x, y), couleur, 0.55, 2)
    y += 34

    if porte_utils.est_connecte():
        actif = porte_utils.get_actif()
        texte(panneau, f"Systeme {'ON' if actif else 'OFF'} - {porte_utils.get_etat()}",
              (x, y), VERT if actif else ROUGE)
        y += 24
        cv2.circle(panneau, (x + 8, y - 5), 8, ROUGE if porte_utils.get_led_rouge() else GRIS, -1)
        cv2.circle(panneau, (x + 30, y - 5), 8, VERT if porte_utils.get_led_verte() else GRIS, -1)
        texte(panneau, f"LED   Porte : {porte_utils.get_angle()} deg", (x + 48, y))
        y += 22
        texte(panneau, f"Ultrason : {porte_utils.get_distance()} cm "
                       f"({'visage demande' if demande else 'personne'})", (x, y), GRIS, 0.45)
        y += 20
        lcd = porte_utils.get_lcd()
        if lcd:
            texte(panneau, f"LCD: {lcd[0]} / {lcd[1]}"[:40], (x, y), GRIS, 0.4)
    else:
        texte(panneau, "Arduino non connecte", (x, y), ROUGE)

    # Personnes inscrites (nombre de photos, calculé avec pandas)
    y = image.shape[0] - 110
    texte(panneau, "Personnes autorisees :", (x, y), GRIS, 0.45)
    for nom, nb in list(reconnaisseur.personnes().items())[:4]:
        y += 18
        texte(panneau, f"{en_ascii(nom)} ({nb} photos)", (x, y), BLANC, 0.45)
    texte(panneau, f"{fps:.0f} FPS   {tableau_aliot.resume_connexion()}", (x, image.shape[0] - 30),
          VERT if tableau_aliot.est_connecte() else GRIS, 0.4)
    texte(panneau, "t = reentrainer   q = quitter", (x, image.shape[0] - 10), GRIS, 0.4)
    return panneau


# ---------- Programme principal ----------
def main():
    print("Chargement de FaceNet et des visages inscrits...")
    reconnaisseur = ReconnaisseurVisages()
    camera = Camera()
    tableau_aliot.demarrer()
    decideur = Decideur()
    threading.Thread(target=executer_actions, daemon=True).start()

    # Dès que l'Arduino est connecté : système ON (il démarre OFF), et mode visage
    # (AUTO:OFF) : l'ultrason n'ouvre plus la porte tout seul, il demande le visage.
    def preparer_la_porte():
        while not porte_utils.est_connecte():
            time.sleep(0.5)
        time.sleep(1.5)
        porte_utils.ouverture_automatique(False)
        porte_utils.set_systeme(True)

    threading.Thread(target=preparer_la_porte, daemon=True).start()

    derniere_demande = 0.0
    dernier_evenement = ""
    temps_precedent = time.time()
    fps = 0.0
    cv2.namedWindow(FENETRE, cv2.WINDOW_NORMAL)

    try:
        while True:
            image = camera.lire()
            if image is None:
                continue
            image = cv2.flip(image, 1)   # effet miroir : plus naturel devant la caméra

            # 1. Détection et reconnaissance des visages (FaceNet + scikit-learn)
            visages = reconnaisseur.analyser(image)

            # 2. L'Arduino demande-t-il un visage ? (quelqu'un à moins de 40 cm)
            for evenement in porte_utils.get_evenements():
                if evenement == "VISAGE_DEMANDE":
                    derniere_demande = time.time()
                    decideur = Decideur()               # nouvelle personne : on repart de zéro
                    file_actions.put((bip_demande, ()))
            demande = visage_demande(derniere_demande)

            # 3. Décision : ouvrir, refuser ou attendre (seulement si le visage est demandé)
            decision = decideur.mettre_a_jour(visages if demande else [])
            if decision is not None:
                photo = image.copy()
                if decision[0] == "AUTORISE":
                    nom = decision[1]
                    distance = min(d for (*_, n, d) in visages if n == nom)
                    verrouillee = not porte_utils.get_actif()
                    dernier_evenement = "Acces refuse (verrouillee)" if verrouillee else f"Bienvenue {en_ascii(nom)}"
                    file_actions.put((acces_autorise, (nom, distance, photo)))
                else:
                    distance = min((d for (*_, d) in visages if d is not None), default=None)
                    dernier_evenement = "Acces refuse (inconnu)"
                    file_actions.put((acces_refuse, (distance, photo)))

            # 4. Affichage
            dessiner_visages(image, visages)
            maintenant = time.time()
            fps = 0.9 * fps + 0.1 / max(maintenant - temps_precedent, 1e-3)
            temps_precedent = maintenant
            cv2.imshow(FENETRE, dessiner_panneau(image, decideur, reconnaisseur,
                                                 dernier_evenement, fps, demande))

            touche = cv2.waitKey(1) & 0xFF
            if touche in (ord("q"), 27) or cv2.getWindowProperty(FENETRE, cv2.WND_PROP_VISIBLE) < 1:
                break
            if touche == ord("t"):
                nb = reconnaisseur.entrainer()
                dernier_evenement = f"Reentraine : {nb} photos"
    finally:
        porte_utils.ouverture_automatique(True)   # l'ultrason retrouve son rôle (itération 3)
        camera.fermer()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
