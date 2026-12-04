"""Reconnaissance faciale avec FaceNet (PyTorch) et scikit-learn.

Les photos de visages/<nom>/*.jpg forment le jeu d'inscription. FaceNet,
préentraîné, transforme chaque visage en vecteur de 512 valeurs (embedding).
scikit-learn apprend ensuite à retrouver l'exemple le plus proche. pandas sert
à construire et trier le manifeste des images et de leurs étiquettes.

Ce programme ne réentraîne pas les poids FaceNet avec les photos locales.
"""

from pathlib import Path

import cv2
import numpy as np
import pandas as pd

import config
from camera import lire_image


TAILLE_VISAGE = (160, 160)
NOM_CASCADE = "haarcascade_frontalface_default.xml"
EXTENSIONS_IMAGES = {".jpg", ".jpeg", ".png"}


def trouver_cascade():
    """Trouve le classificateur Haar selon l'installation d'OpenCV."""
    dossiers = [config.DOSSIER_BASE,
                Path("/usr/share/opencv4/haarcascades"),
                Path("/usr/share/opencv/haarcascades")]
    if hasattr(cv2, "data"):
        dossiers.insert(1, Path(cv2.data.haarcascades))
    for dossier in dossiers:
        chemin = dossier / NOM_CASCADE
        if chemin.exists():
            return chemin
    raise RuntimeError(
        f"{NOM_CASCADE} introuvable. Installez OpenCV ou copiez le fichier "
        "dans le dossier python/."
    )


def charger_cascade(chemin):
    """Charge le XML en mémoire pour prendre en charge les chemins Windows accentués."""
    stockage = cv2.FileStorage(
        chemin.read_text(encoding="utf-8"),
        cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY,
    )
    detecteur = cv2.CascadeClassifier()
    if not detecteur.read(stockage.getFirstTopLevelNode()):
        raise RuntimeError(f"Impossible de charger le détecteur Haar : {chemin}")
    return detecteur


class ReconnaisseurVisages:
    """Détecte les visages, calcule leurs embeddings et identifie les inscrits."""

    def __init__(self, dossier=config.DOSSIER_VISAGES,
                 seuil_distance=None, seuil=None):
        self.dossier = Path(dossier)
        # `seuil` est conservé pour compatibilité avec l'ancien constructeur LBPH.
        # LBPH et la distance cosinus ne sont pas sur la même échelle : on ne
        # réutilise donc pas l'ancien seuil 70.
        if seuil_distance is None:
            seuil_distance = getattr(config, "SEUIL_DISTANCE_VISAGE", 0.35)
        self.seuil_distance = float(seuil_distance)
        self.detecteur = charger_cascade(trouver_cascade())
        self.modele_embedding = self._creer_modele_embedding()
        self.classifieur = None
        self.noms = {}
        self.manifeste = pd.DataFrame(columns=["chemin", "nom", "etiquette"])
        self.entrainer()

    @staticmethod
    def _creer_modele_embedding():
        """Charge FaceNet préentraîné, avec un message clair si les dépendances manquent."""
        try:
            import torch
            from facenet_pytorch import InceptionResnetV1
        except ImportError as erreur:
            raise RuntimeError(
                "Dépendances manquantes. Installez pandas, scikit-learn, torch, "
                "torchvision et facenet-pytorch (voir requirements.txt)."
            ) from erreur

        appareil = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        try:
            modele = InceptionResnetV1(pretrained="vggface2").eval().to(appareil)
        except Exception as erreur:
            raise RuntimeError(
                "Impossible de charger FaceNet. Au premier démarrage, une "
                "connexion Internet est nécessaire pour télécharger ses poids."
            ) from erreur
        return modele, torch, appareil

    def detecter(self, gris):
        """Retourne les rectangles (x, y, largeur, hauteur) des visages."""
        return self.detecteur.detectMultiScale(
            gris, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80)
        )

    def _calculer_embedding(self, visage):
        """Convertit un visage BGR ou gris en embedding FaceNet normalisé."""
        modele, torch, appareil = self.modele_embedding
        if visage.ndim == 2:
            rgb = cv2.cvtColor(visage, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(visage, cv2.COLOR_BGR2RGB)
        rgb = cv2.resize(rgb, TAILLE_VISAGE, interpolation=cv2.INTER_AREA)

        # FaceNet attend des pixels normalisés autour de zéro, au format NCHW.
        pixels = (rgb.astype(np.float32) - 127.5) / 128.0
        tenseur = torch.from_numpy(pixels).permute(2, 0, 1).unsqueeze(0)
        tenseur = tenseur.to(appareil)
        with torch.no_grad():
            embedding = modele(tenseur).cpu().numpy()[0]
        return embedding.astype(np.float32)

    def entrainer(self):
        """Construit le classifieur à partir de visages/<nom>/*.(jpg|jpeg|png)."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        lignes = []
        personnes = sorted(p for p in self.dossier.iterdir() if p.is_dir())
        self.noms = {numero: personne.name
                     for numero, personne in enumerate(personnes)}

        for etiquette, personne in self.noms.items():
            dossier_personne = self.dossier / personne
            for fichier in sorted(dossier_personne.iterdir()):
                if fichier.is_file() and fichier.suffix.lower() in EXTENSIONS_IMAGES:
                    lignes.append({
                        "chemin": fichier,
                        "nom": personne,
                        "etiquette": etiquette,
                    })

        self.manifeste = pd.DataFrame(lignes, columns=["chemin", "nom", "etiquette"])
        embeddings, etiquettes = [], []
        for ligne in self.manifeste.itertuples(index=False):
            image = lire_image(ligne.chemin, cv2.IMREAD_COLOR)
            if image is None or image.size == 0:
                print(f"[visages] image illisible, ignorée : {ligne.chemin}")
                continue
            try:
                embeddings.append(self._calculer_embedding(image))
                etiquettes.append(int(ligne.etiquette))
            except (cv2.error, ValueError) as erreur:
                print(f"[visages] image invalide, ignorée : {ligne.chemin} ({erreur})")

        if not embeddings:
            self.classifieur = None
            print(f"[visages] aucune image d'inscription trouvée dans {self.dossier}")
            return 0

        # KNN à un voisin sur la distance cosinus : conserve les exemples et
        # permet de rejeter un visage trop éloigné des personnes inscrites.
        from sklearn.neighbors import KNeighborsClassifier

        self.classifieur = KNeighborsClassifier(
            n_neighbors=1,
            metric="cosine",
            algorithm="brute",
        )
        self.classifieur.fit(np.vstack(embeddings), np.asarray(etiquettes))
        print(f"[visages] {len(embeddings)} images; "
              f"{len(set(etiquettes))} personne(s) inscrite(s)")
        return len(embeddings)

    def analyser(self, image):
        """Retourne (x, y, l, h, nom, distance); nom=None si inconnu."""
        gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        resultats = []
        for x, y, largeur, hauteur in self.detecter(gris):
            nom, distance = None, None
            if self.classifieur is not None:
                visage = image[y:y + hauteur, x:x + largeur]
                embedding = self._calculer_embedding(visage).reshape(1, -1)
                distances, _ = self.classifieur.kneighbors(embedding, n_neighbors=1)
                prediction = int(self.classifieur.predict(embedding)[0])
                distance = float(distances[0][0])
                if distance <= self.seuil_distance:
                    nom = self.noms.get(prediction)
            resultats.append((x, y, largeur, hauteur, nom, distance))
        return resultats
