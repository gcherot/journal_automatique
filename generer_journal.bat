@echo off
REM Windows : double-cliquez ce fichier pour generer le journal.
cd /d "%~dp0"

REM Active l'environnement virtuel s'il existe (cree par : python -m venv .venv).
if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

python generer_journal.py
