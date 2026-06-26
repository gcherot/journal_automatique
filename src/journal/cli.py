"""Interface en ligne de commande.

Exemple :

    journal examples/activite_demo --out journal.pdf

Le CLI orchestre le pipeline complet : chargement de l'activité et de la
configuration, analyse des images, construction du :class:`~journal.models.PageLayout`
puis rendu PDF.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from journal.config import load_config
from journal.imaging.analyze import analyze_all
from journal.layout.engine import build_page_layout
from journal.layout.template import load_templates
from journal.loader import load_activity
from journal.render.pdf import PdfRenderer

#: Racine du dépôt (……/src/journal/cli.py → remonte de 3 niveaux).
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CONFIG = _PROJECT_ROOT / "config"
_DEFAULT_TEMPLATES = _PROJECT_ROOT / "templates"
_DEFAULT_FONTS = _PROJECT_ROOT / "assets" / "fonts"


def build_parser() -> argparse.ArgumentParser:
    """Construit le parseur d'arguments de la commande ``journal``."""
    parser = argparse.ArgumentParser(
        prog="journal",
        description="Génère la page PDF d'une activité de journal de maternelle.",
    )
    parser.add_argument(
        "activity_dir",
        type=Path,
        help="Dossier de l'activité (contient activite.toml et photos/).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("journal.pdf"),
        help="Chemin du PDF de sortie (défaut : journal.pdf).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=_DEFAULT_CONFIG,
        help="Dossier de configuration (page.toml, theme.toml).",
    )
    parser.add_argument(
        "--templates",
        type=Path,
        default=_DEFAULT_TEMPLATES,
        help="Dossier des gabarits JSON.",
    )
    return parser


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
    config = load_config(config_dir)
    templates_by_count = load_templates(templates_dir)

    activity = load_activity(activity_dir)
    photos = analyze_all(activity.photo_paths)

    layout = build_page_layout(activity, photos, config, templates_by_count)

    renderer = PdfRenderer(config.theme, fonts_dir=_DEFAULT_FONTS)
    return renderer.render([layout], out_path)


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée du script console. Renvoie un code de sortie."""
    args = build_parser().parse_args(argv)
    try:
        out = run(
            activity_dir=args.activity_dir,
            out_path=args.out,
            config_dir=args.config,
            templates_dir=args.templates,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1

    print(f"PDF généré : {out}")
    return 0
