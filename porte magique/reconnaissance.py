"""
Reconnaissance faciale avec FaceNet (PyTorch), scikit-learn et pandas
(code d'Ernst Junior, adapté au dossier « porte magique »).

1. OpenCV (détecteur de Haar) trouve les visages dans l'image.
2. FaceNet, un réseau de neurones déjà entraîné (PyTorch), transforme chaque
   visage en un vecteur de 512 nombres (embedding). Deux photos de la même
   personne donnent des vecteurs proches.
3. pandas construit le manifeste des photos d'inscription : visages/<nom>/*.jpg.
4. scikit-learn (KNN, 1 voisin, distance cosinus) cherche la photo inscrite la
   plus proche. Si elle est trop loin (> SEUIL_DISTANCE), le visage est inconnu.

Les poids de FaceNet ne sont pas réentraînés avec nos photos : on ajoute une
personne simplement en ajoutant ses photos (enregistrer_visage.py).
"""

from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from camera import lire_image

DOSSIER_VISAGES = Path(__file__).resolve().parent / "visages"
TAILLE_VISAGE = (160, 160)          # taille d'entrée de FaceNet
# Distance cosinus (0 à 2) : au-dessus du seuil, le visage est inconnu.
# Calibré le 7 décembre : vraies photos de Junior prises par la porte 0,09 à 0,21,
# image de bruit 0,26, faux visages (fond, écran) 0,41 à 0,65. Le seuil de 0,35
# du départ acceptait le bruit comme « Junior ».
SEUIL_DISTANCE = 0.25
EXTENSIONS_IMAGES = {".jpg", ".jpeg", ".png"}
NOM_CASCADE = "haarcascade_frontalface_default.xml"


def charger_detecteur_haar():
    """Charge le détecteur de visages de Haar. Le XML est lu en mémoire,
    parce qu'OpenCV n'ouvre pas les chemins avec accents sous Windows."""
    chemin = Path(cv2.data.haarcascades) / NOM_CASCADE
    stockage = cv2.FileStorage(chemin.read_text(encoding="utf-8"),
                               cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY)
    detecteur = cv2.CascadeClassifier()
    if not detecteur.read(stockage.getFirstTopLevelNode()):
        raise RuntimeError(f"Impossible de charger le détecteur de Haar : {chemin}")
    return detecteur


class ReconnaisseurVisages:
    """Détecte les visages, calcule leurs embeddings et reconnaît les inscrits."""

    def __init__(self, dossier=DOSSIER_VISAGES, seuil_distance=SEUIL_DISTANCE):
        self.dossier = Path(dossier)
        self.seuil_distance = float(seuil_distance)
        self.detecteur = charger_detecteur_haar()
        self.modele, self.torch, self.appareil = self._charger_facenet()
        self.classifieur = None
        self.noms = {}
        self.manifeste = pd.DataFrame(columns=["chemin", "nom", "etiquette"])
        self.entrainer()

    @staticmethod
    def _charger_facenet():
        """FaceNet préentraîné (VGGFace2). Au premier lancement, ses poids
        (environ 110 Mo) sont téléchargés : il faut Internet une fois."""
        try:
            import torch
            from facenet_pytorch import InceptionResnetV1
        except ImportError as erreur:
            raise RuntimeError("Il manque torch ou facenet-pytorch : "
                               "pip install -r requirements.txt") from erreur
        appareil = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        modele = InceptionResnetV1(pretrained="vggface2").eval().to(appareil)
        return modele, torch, appareil

    def detecter(self, gris):
        """Rectangles (x, y, largeur, hauteur) des visages d'une image en gris."""
        return self.detecteur.detectMultiScale(gris, scaleFactor=1.2,
                                               minNeighbors=5, minSize=(80, 80))

    def embedding(self, visage):
        """Visage (BGR ou gris) -> vecteur FaceNet de 512 nombres."""
        if visage.ndim == 2:
            rgb = cv2.cvtColor(visage, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(visage, cv2.COLOR_BGR2RGB)
        rgb = cv2.resize(rgb, TAILLE_VISAGE, interpolation=cv2.INTER_AREA)
        # FaceNet attend des pixels centrés autour de 0, au format (1, 3, 160, 160)
        pixels = (rgb.astype(np.float32) - 127.5) / 128.0
        tenseur = self.torch.from_numpy(pixels).permute(2, 0, 1).unsqueeze(0).to(self.appareil)
        with self.torch.no_grad():
            return self.modele(tenseur).cpu().numpy()[0].astype(np.float32)

    def entrainer(self):
        """Construit le classifieur à partir de visages/<nom>/*.jpg.
        Retourne le nombre de photos utilisées."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        personnes = sorted(p.name for p in self.dossier.iterdir() if p.is_dir())
        self.noms = dict(enumerate(personnes))

        # Manifeste pandas : une ligne par photo (chemin, nom, étiquette)
        lignes = [{"chemin": fichier, "nom": nom, "etiquette": etiquette}
                  for etiquette, nom in self.noms.items()
                  for fichier in sorted((self.dossier / nom).iterdir())
                  if fichier.suffix.lower() in EXTENSIONS_IMAGES]
        self.manifeste = pd.DataFrame(lignes, columns=["chemin", "nom", "etiquette"])

        vecteurs, etiquettes = [], []
        for ligne in self.manifeste.itertuples(index=False):
            image = lire_image(ligne.chemin)
            if image is None or image.size == 0:
                print(f"[visages] photo illisible, ignorée : {ligne.chemin}")
                continue
            vecteurs.append(self.embedding(image))
            etiquettes.append(int(ligne.etiquette))

        if not vecteurs:
            self.classifieur = None
            print(f"[visages] aucune photo d'inscription dans {self.dossier}")
            return 0

        from sklearn.neighbors import KNeighborsClassifier
        self.classifieur = KNeighborsClassifier(n_neighbors=1, metric="cosine", algorithm="brute")
        self.classifieur.fit(np.vstack(vecteurs), np.asarray(etiquettes))
        print(f"[visages] {len(vecteurs)} photos, personnes inscrites : {', '.join(personnes)}")
        return len(vecteurs)

    def personnes(self):
        """Nombre de photos par personne inscrite (calculé avec pandas)."""
        if self.manifeste.empty:
            return {}
        return self.manifeste.groupby("nom").size().to_dict()

    def identifier(self, visage):
        """(nom, distance) du visage ; nom = None s'il est inconnu."""
        if self.classifieur is None:
            return None, None
        vecteur = self.embedding(visage).reshape(1, -1)
        distances, _ = self.classifieur.kneighbors(vecteur, n_neighbors=1)
        distance = float(distances[0][0])
        etiquette = int(self.classifieur.predict(vecteur)[0])
        nom = self.noms.get(etiquette) if distance <= self.seuil_distance else None
        return nom, distance

    def analyser(self, image):
        """Liste de (x, y, largeur, hauteur, nom, distance) pour chaque visage."""
        gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        resultats = []
        for x, y, largeur, hauteur in self.detecter(gris):
            # Visage en gris, comme les photos d'inscription (enregistrer_visage.py)
            nom, distance = self.identifier(gris[y:y + hauteur, x:x + largeur])
            resultats.append((int(x), int(y), int(largeur), int(hauteur), nom, distance))
        return resultats
