#!/bin/bash
# macOS : double-cliquez ce fichier pour générer le journal.
# (Si « autorisation refusée », faites une fois : clic droit ▸ Ouvrir, ou dans le
#  Terminal : chmod +x Generer_journal.command)
cd "$(dirname "$0")" || exit 1

# Active l'environnement virtuel s'il existe (créé par : python3 -m venv .venv).
if [ -f ".venv/bin/activate" ]; then
  source ".venv/bin/activate"
fi

python3 generer_journal.py
