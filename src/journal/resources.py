"""Emplacement des fichiers fournis avec le programme (configuration, polices).

Deux cas :

- **lancé depuis les sources** (double-clic sur les lanceurs, ligne de commande) :
  les ressources sont à la racine du dépôt (``config/``, ``assets/fonts/``) ;
- **lancé depuis l'application Windows** (.exe construit par PyInstaller) : elles
  sont décompressées dans un dossier temporaire indiqué par ``sys._MEIPASS``.
"""

from __future__ import annotations

import sys
from pathlib import Path


def resource_root() -> Path:
    """Dossier contenant ``config/`` et ``assets/``."""
    frozen_dir = getattr(sys, "_MEIPASS", None)
    if frozen_dir:  # application empaquetée (.exe)
        return Path(frozen_dir)
    # Sources : …/src/journal/resources.py → racine du dépôt (3 niveaux au-dessus).
    return Path(__file__).resolve().parents[2]


def config_dir() -> Path:
    """Dossier de configuration (``page.toml``, ``theme.toml``)."""
    return resource_root() / "config"


def fonts_dir() -> Path:
    """Dossier des polices (``*.ttf``)."""
    return resource_root() / "assets" / "fonts"
