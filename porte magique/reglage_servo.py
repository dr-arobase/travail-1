"""
Réglage du servomoteur de la porte (broche 9).

Une petite fenêtre pour trouver les bons angles :
  1. Avec + et - (ou les flèches du clavier), tourne le servo jusqu'à ce que
     la porte soit bien FERMÉE, puis clique « Porte fermée = ici ».
  2. Pareil pour la porte bien OUVERTE : « Porte ouverte = ici ».
  3. « Tester » fait aller la porte d'une position à l'autre.
  4. « Enregistrer et téléverser » écrit les 2 angles dans porte_magique.ino
     (ANGLE_FERME, ANGLE_OUVERT) et téléverse le code dans l'Arduino.

Fermer d'abord la porte (iteration3_gestes.py ou iteration4_visage.py) et le
Moniteur série : un seul programme peut utiliser l'Arduino à la fois.
"""

import re
import shutil
import subprocess
import tkinter as tk
from pathlib import Path

import porte_utils

FICHIER_INO = Path(__file__).resolve().parent / "porte_magique" / "porte_magique.ino"
ARDUINO_CLI = shutil.which("arduino-cli") or r"C:\Program Files\Arduino CLI\arduino-cli.exe"


def lire_angles_du_code():
    """(ANGLE_FERME, ANGLE_OUVERT) écrits dans porte_magique.ino."""
    code = FICHIER_INO.read_text(encoding="utf-8")
    ferme = int(re.search(r"ANGLE_FERME\s*=\s*(\d+)", code).group(1))
    ouvert = int(re.search(r"ANGLE_OUVERT\s*=\s*(\d+)", code).group(1))
    return ferme, ouvert


def ecrire_angles_dans_le_code(ferme, ouvert):
    code = FICHIER_INO.read_text(encoding="utf-8")
    code = re.sub(r"(ANGLE_FERME\s*=\s*)\d+", rf"\g<1>{ferme}", code, count=1)
    code = re.sub(r"(ANGLE_OUVERT\s*=\s*)\d+", rf"\g<1>{ouvert}", code, count=1)
    FICHIER_INO.write_text(code, encoding="utf-8")


class Reglage(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Réglage du servo de la porte")
        self.configure(bg="#231e2d", padx=20, pady=16)
        self.resizable(False, False)

        self.angle_ferme, self.angle_ouvert = lire_angles_du_code()
        self.angle = self.angle_ferme

        police = ("Segoe UI", 11)
        grande = ("Segoe UI", 40, "bold")
        bouton = {"font": ("Segoe UI", 12, "bold"), "width": 5, "bg": "#3b2f6b", "fg": "white",
                  "activebackground": "#5b3fa0", "relief": "flat", "cursor": "hand2"}
        texte = {"bg": "#231e2d", "fg": "#eeeeee", "font": police}

        tk.Label(self, text="Angle du servo (broche 9)", **texte).grid(row=0, column=0, columnspan=4)
        self.etiquette_angle = tk.Label(self, text="", bg="#231e2d", fg="#ffd84d", font=grande)
        self.etiquette_angle.grid(row=1, column=0, columnspan=4, pady=(0, 4))

        for colonne, pas in enumerate((-10, -1, +1, +10)):
            tk.Button(self, text=f"{pas:+d}", command=lambda p=pas: self.changer(p), **bouton) \
                .grid(row=2, column=colonne, padx=4)

        self.curseur = tk.Scale(self, from_=0, to=180, orient="horizontal", length=320,
                                showvalue=False, bg="#231e2d", troughcolor="#3b2f6b",
                                highlightthickness=0, command=lambda v: self.aller_a(int(v)))
        self.curseur.grid(row=3, column=0, columnspan=4, pady=10)

        # Positions enregistrées
        self.etiquette_ferme = tk.Label(self, **texte)
        self.etiquette_ferme.grid(row=4, column=0, columnspan=2, sticky="w")
        tk.Button(self, text="Porte fermée = ici", command=self.noter_ferme, **{**bouton, "width": 16}) \
            .grid(row=4, column=2, columnspan=2, pady=3)
        self.etiquette_ouvert = tk.Label(self, **texte)
        self.etiquette_ouvert.grid(row=5, column=0, columnspan=2, sticky="w")
        tk.Button(self, text="Porte ouverte = ici", command=self.noter_ouvert, **{**bouton, "width": 16}) \
            .grid(row=5, column=2, columnspan=2, pady=3)

        tk.Button(self, text="Tester : fermer", command=lambda: self.aller_a(self.angle_ferme),
                  **{**bouton, "width": 14}).grid(row=6, column=0, columnspan=2, pady=(12, 3))
        tk.Button(self, text="Tester : ouvrir", command=lambda: self.aller_a(self.angle_ouvert),
                  **{**bouton, "width": 14}).grid(row=6, column=2, columnspan=2, pady=(12, 3))
        tk.Button(self, text="Enregistrer et téléverser", command=self.enregistrer,
                  **{**bouton, "width": 32, "bg": "#2e7d4f"}).grid(row=7, column=0, columnspan=4, pady=(8, 4))

        self.statut = tk.Label(self, text="", wraplength=330, justify="left", **texte)
        self.statut.grid(row=8, column=0, columnspan=4, pady=(6, 0))

        # Clavier : flèches = 1 degré, Maj + flèches = 10 degrés
        self.bind("<Right>", lambda e: self.changer(+1))
        self.bind("<Left>", lambda e: self.changer(-1))
        self.bind("<Shift-Right>", lambda e: self.changer(+10))
        self.bind("<Shift-Left>", lambda e: self.changer(-10))

        self.aller_a(self.angle)
        self.after(500, self.rafraichir)

    # ---------- Servo ----------
    def changer(self, pas):
        self.aller_a(self.angle + pas)

    def aller_a(self, angle):
        self.angle = max(0, min(180, int(angle)))
        if self.curseur.get() != self.angle:
            self.curseur.set(self.angle)
        porte_utils.regler_servo(self.angle)
        self.afficher()

    def noter_ferme(self):
        self.angle_ferme = self.angle
        self.afficher(f"Porte fermée enregistrée à {self.angle}°.")

    def noter_ouvert(self):
        self.angle_ouvert = self.angle
        self.afficher(f"Porte ouverte enregistrée à {self.angle}°.")

    # ---------- Affichage ----------
    def afficher(self, message=None):
        self.etiquette_angle.config(text=f"{self.angle}°")
        self.etiquette_ferme.config(text=f"Fermée : {self.angle_ferme}°")
        self.etiquette_ouvert.config(text=f"Ouverte : {self.angle_ouvert}°")
        if message:
            self.statut.config(text=message, fg="#7ee0a0")

    def rafraichir(self):
        """Montre la position réelle du servo, envoyée par l'Arduino chaque seconde."""
        if porte_utils.est_connecte():
            reel = porte_utils.get_angle()
            if not self.statut.cget("text") or self.statut.cget("text").startswith("Arduino"):
                self.statut.config(text=f"Arduino connecté ({porte_utils.port()}) - "
                                        f"position réelle : {reel}°", fg="#aaaaaa")
        else:
            self.statut.config(text="Arduino non connecté : fermer la porte et le Moniteur série.",
                               fg="#ff7070")
        self.after(500, self.rafraichir)

    # ---------- Enregistrer dans le code Arduino ----------
    def enregistrer(self):
        ecrire_angles_dans_le_code(self.angle_ferme, self.angle_ouvert)
        port = porte_utils.port()
        if port is None or not Path(ARDUINO_CLI).exists():
            self.statut.config(text=f"Angles écrits dans porte_magique.ino (fermée {self.angle_ferme}°, "
                                    f"ouverte {self.angle_ouvert}°). Téléverse-le avec Arduino IDE.",
                               fg="#ffd84d")
            return
        self.statut.config(text="Téléversement en cours...", fg="#ffd84d")
        self.update()
        porte_utils.liberer_port()                    # libère le port pour téléverser
        resultat = subprocess.run([ARDUINO_CLI, "compile", "--fqbn", "arduino:avr:uno", "-u",
                                   "-p", port, str(FICHIER_INO.parent)],
                                  capture_output=True, text=True,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        porte_utils.connecter()
        if resultat.returncode == 0:
            self.statut.config(text=f"C'est fait : fermée {self.angle_ferme}°, ouverte {self.angle_ouvert}°, "
                                    "téléversé dans l'Arduino.", fg="#7ee0a0")
            self.aller_a(self.angle_ferme)
        else:
            erreur = (resultat.stderr or resultat.stdout).strip().splitlines()[-1:]
            self.statut.config(text=f"Angles écrits dans le code, mais le téléversement a échoué : "
                                    f"{erreur[0] if erreur else '?'}", fg="#ff7070")


if __name__ == "__main__":
    Reglage().mainloop()
