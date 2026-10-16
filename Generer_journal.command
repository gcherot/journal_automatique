#!/bin/bash
# =============================================================================
#  macOS : double-cliquez ce fichier pour générer le journal.
#
#  - Première utilisation : installe automatiquement ce qu'il faut (quelques
#    minutes, connexion Internet nécessaire). Les fois suivantes : immédiat.
#  - Si macOS refuse de l'ouvrir : clic droit ▸ Ouvrir (une seule fois).
# =============================================================================
cd "$(dirname "$0")" || exit 1

pause() { echo; read -r -p "Appuyez sur Entrée pour fermer…" _; }

# 1. Python est-il installé ?
# (le python3 fourni par Apple est souvent trop ancien : il faut 3.11 ou plus)
if ! command -v python3 >/dev/null 2>&1 \
   || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "❌ Python 3.11 (ou plus récent) n'est pas installé sur ce Mac."
  echo "   Installez-le depuis https://www.python.org/downloads/ puis relancez."
  pause; exit 1
fi

# 2. Environnement dédié (.venv), créé et installé au premier lancement, puis
#    réinstallé automatiquement si la liste des dépendances (pyproject.toml) change.
STAMP=".venv/.installe"
if [ ! -f ".venv/bin/activate" ] || [ "pyproject.toml" -nt "$STAMP" ]; then
  echo "Installation des composants nécessaires (première utilisation ou mise à jour)…"
  python3 -m venv .venv || { echo "❌ Impossible de créer l'environnement."; pause; exit 1; }
  # shellcheck disable=SC1091
  source ".venv/bin/activate"
  python -m pip install --quiet --upgrade pip
  if ! python -m pip install --quiet -e .; then
    echo "❌ L'installation a échoué (vérifiez la connexion Internet), puis relancez."
    pause; exit 1
  fi
  touch "$STAMP"
  echo "✅ Installation terminée."
  echo
else
  # shellcheck disable=SC1091
  source ".venv/bin/activate"
fi

# 3. Génération (le script Python gère le choix du dossier et les messages).
python generer_journal.py
