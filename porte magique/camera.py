"""
Caméra de la porte : caméra du Raspberry Pi (picamera2) ou webcam (OpenCV).
Utilisée par l'itération 3 (gestes) et l'itération 4 (visages).
"""

import cv2
import numpy as np

LARGEUR, HAUTEUR = 640, 480


class Camera:
    def __init__(self):
        self.picam = None
        self.webcam = None
        try:
            from picamera2 import Picamera2
            self.picam = Picamera2()
            config = self.picam.create_preview_configuration(
                main={"size": (LARGEUR, HAUTEUR), "format": "RGB888"})  # ordre BGR pour OpenCV
            self.picam.configure(config)
            self.picam.start()
            self.nom = "Camera Raspberry Pi"
        except Exception:
            self.picam = None
            self.webcam = cv2.VideoCapture(0)
            self.webcam.set(cv2.CAP_PROP_FRAME_WIDTH, LARGEUR)
            self.webcam.set(cv2.CAP_PROP_FRAME_HEIGHT, HAUTEUR)
            if not self.webcam.isOpened():
                raise RuntimeError("Caméra introuvable ou occupée (fermer l'app Caméra, Teams...).")
            self.nom = "Webcam"
        print(f"Caméra : {self.nom}")

    def lire(self):
        if self.picam is not None:
            return self.picam.capture_array()
        ok, image = self.webcam.read()
        return image if ok else None

    def fermer(self):
        if self.picam is not None:
            self.picam.stop()
        if self.webcam is not None:
            self.webcam.release()


# cv2.imread / cv2.imwrite échouent sous Windows si le chemin contient des
# accents (« Collège ») : on passe par numpy pour lire et écrire les fichiers.
def lire_image(chemin, flags=cv2.IMREAD_COLOR):
    donnees = np.fromfile(str(chemin), dtype=np.uint8)
    return cv2.imdecode(donnees, flags) if donnees.size else None


def ecrire_image(chemin, image):
    ok, donnees = cv2.imencode(".jpg", image)
    if ok:
        donnees.tofile(str(chemin))
    return ok
