"""Interface en ligne de commande.

Exemple :

    journal examples/activite_demo --out journal.pdf

Le CLI orchestre le pipeline complet : chargement de l'activité et de la
configuration, analyse des images, construction du :class:`~journal.models.PageLayout`
puis rendu PDF.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    """Construit le parseur d'arguments de la commande ``journal``."""
    ...


def run(
    activity_dir: Path,
    out_path: Path,
    config_dir: Path,
    templates_dir: Path,
) -> Path:
    """Exécute le pipeline pour une activité et écrit le PDF.

    Args:
        activity_dir: Dossier de l'activité à traiter.
        out_path: Chemin du PDF de sortie.
        config_dir: Dossier de configuration (``page.toml``, ``theme.toml``).
        templates_dir: Dossier des gabarits JSON.

    Returns:
        Le chemin du PDF généré.
    """
    ...


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée du script console. Renvoie un code de sortie."""
    ...
