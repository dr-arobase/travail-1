@echo off
rem Double-cliquer pour régler les angles du servo (porte fermée / ouverte)
cd /d "%~dp0"
venv\Scripts\python.exe reglage_servo.py
