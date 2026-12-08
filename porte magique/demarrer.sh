#!/usr/bin/env bash
# Démarre la porte magique sous Linux (Raspberry Pi ou PC), depuis ce dossier :
#     ./demarrer.sh                         itération 3 (gestes)
#     ./demarrer.sh iteration4_visage.py    itération 4 (visages)
#     ./demarrer.sh reglage_servo.py        réglage des angles du servo
#     ./demarrer.sh tester_tout.py          tests
#
# Au premier lancement, le script crée l'environnement Python (venv) et installe
# les librairies : ça prend du temps (PyTorch est gros), il faut Internet.

set -e
cd "$(dirname "$0")"
programme="${1:-iteration3_gestes.py}"

# 1. Premier lancement : créer l'environnement Python et installer les librairies.
#    --system-site-packages : le venv voit picamera2, installé par apt (caméra du Pi).
if [ ! -x venv/bin/python ]; then
    echo "Premier lancement : création de l'environnement Python..."
    python3 -m venv --system-site-packages venv
    venv/bin/python -m pip install --upgrade pip
    venv/bin/python -m pip install torch==2.2.2 torchvision==0.17.2 \
        --index-url https://download.pytorch.org/whl/cpu
    venv/bin/python -m pip install -r requirements.txt
fi

# 2. Activer l'environnement
source venv/bin/activate
export PYTHONIOENCODING=utf-8

# 3. Objets ALIOT à connecter : toujours les deux (projet « Porte magique » et rasp_door)
export PORTE_OBJETS="porte_magique,rasp_door"

# 4. Lancer la porte
echo "Environnement actif : $(python --version)"
echo "Démarrage de $programme... (q ou Échap pour quitter)"
python "$programme"
