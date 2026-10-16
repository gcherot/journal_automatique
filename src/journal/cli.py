"""Interface en ligne de commande.

Exemples :

    # Une activité = une page
    journal examples/activite_demo --out journal.pdf

    # Un dossier parent contenant plusieurs activités = un journal multi-pages
    journal mon_journal/ --out journal.pdf

    # Plusieurs dossiers, dans l'ordre indiqué
    journal activite_1/ activite_2/ activite_3/ --out journal.pdf

Le CLI orchestre le pipeline complet : découverte des activités, analyse des images,
construction d'un :class:`~journal.models.PageLayout` par activité, puis rendu de
toutes les pages dans un PDF unique (numérotées en bas au centre).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from journal import resources
from journal.config import load_config
from journal.imaging.analyze import analyze_all, sort_chronologically
from journal.layout.engine import build_cover_layout, build_page_layout
from journal.loader import (
    find_activity_dirs,
    find_cover_dir,
    inherit_header,
    load_activity,
    load_cover,
    warn,
)
from journal.models import PageLayout
from journal.render.pdf import PdfRenderer
from journal.render.pptx import PptxRenderer

#: Configuration et polices fournies avec le programme (sources ou application .exe).
_DEFAULT_CONFIG = resources.config_dir()
_DEFAULT_FONTS = resources.fonts_dir()


def build_parser() -> argparse.ArgumentParser:
    """Construit le parseur d'arguments de la commande ``journal``."""
    parser = argparse.ArgumentParser(
        prog="journal",
        description="Génère un journal PDF (une page par activité) pour la maternelle.",
    )
    parser.add_argument(
        "paths",
        type=Path,
        nargs="+",
        help=(
            "Dossier(s) d'activité, ou un dossier parent contenant plusieurs "
            "activités. Chaque activité produit une page, dans l'ordre indiqué."
        ),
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
        "--cover",
        type=Path,
        default=None,
        help=(
            "Dossier de couverture (couverture.toml + photos/). Par défaut, détecté "
            "automatiquement (dossier contenant couverture.toml)."
        ),
    )
    return parser


def run(
    paths: list[Path],
    out_path: Path,
    config_dir: Path,
    cover_path: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> Path:
    """Exécute le pipeline pour une ou plusieurs activités et écrit le journal PDF.

    Args:
        paths: Dossiers d'activités et/ou dossiers parents (cf. ``find_activity_dirs``).
        out_path: Chemin du PDF de sortie.
        config_dir: Dossier de configuration (``page.toml``, ``theme.toml``).
        cover_path: Dossier de couverture explicite ; sinon détection automatique.
        progress: Fonction appelée avec un court message à chaque étape (utilisée
            par l'interface graphique pour afficher l'avancement).

    Returns:
        Le chemin du PDF généré.

    Raises:
        ValueError: Si aucune activité n'est trouvée.
    """
    try:
        config = load_config(config_dir)
    except KeyError as exc:
        raise ValueError(
            f"Réglage {exc} manquant dans la configuration ({config_dir})."
        ) from exc

    # Détection éventuelle d'une page de couverture (explicite ou automatique).
    cover_dir = cover_path
    if cover_dir is None:
        for path in paths:
            cover_dir = find_cover_dir(path)
            if cover_dir is not None:
                break

    activity_dirs: list[Path] = []
    for path in paths:
        for activity_dir in find_activity_dirs(path):
            if activity_dir not in activity_dirs:  # évite les doublons
                activity_dirs.append(activity_dir)
    if not activity_dirs:
        raise ValueError("Aucune activité trouvée (fichier activite.toml manquant).")

    def step(message: str) -> None:
        if progress is not None:
            progress(message)

    total = len(activity_dirs) + (1 if cover_dir is not None else 0)
    pages: list[PageLayout] = []
    # Valeurs héritées par les activités (classe / période de la couverture).
    default_classe = default_periode = ""
    if cover_dir is not None:
        step(f"Page 1/{total} : couverture")
        cover = load_cover(cover_dir)
        default_classe, default_periode = cover.classe, cover.periode
        cover_photos = analyze_all(cover.photo_paths)
        if config.page.photos.order == "chronologique":
            cover_photos = sort_chronologically(cover_photos)
        round_info = analyze_all([cover.round_photo])[0] if cover.round_photo else None
        pages.append(build_cover_layout(cover, cover_photos, config, round_info))

    for activity_dir in activity_dirs:
        step(f"Page {len(pages) + 1}/{total} : {activity_dir.name}")
        activity = load_activity(activity_dir)
        inherit_header(activity, classe=default_classe, periode=default_periode)
        _check_activity(activity)
        photos = analyze_all(activity.photo_paths)
        if config.page.photos.order == "chronologique":
            photos = sort_chronologically(photos)
        pages.append(build_page_layout(activity, photos, config))

    step("Création du PDF…")
    renderer = PdfRenderer(
        config.theme, fonts_dir=_DEFAULT_FONTS, footer=config.page.footer
    )
    pdf_path = renderer.render(pages, out_path)

    # En plus du PDF : un PowerPoint éditable (mêmes pages), à côté du PDF.
    pptx_path = pdf_path.with_suffix(".pptx")
    step("Création du PowerPoint…")
    try:
        PptxRenderer(config.theme, footer=config.page.footer).render(pages, pptx_path)
    except ImportError as exc:
        print(f"Avertissement : PowerPoint non généré ({exc}).", file=sys.stderr)

    return pdf_path


#: Au-delà, les photos deviennent des vignettes : on prévient l'utilisateur.
_MANY_PHOTOS = 25


def _check_activity(activity) -> None:
    """Avertissements non bloquants sur une activité (beaucoup de photos, accents)."""
    name = activity.source_dir.name
    if len(activity.photo_paths) > _MANY_PHOTOS:
        warn(
            f"« {name} » contient {len(activity.photo_paths)} photos : elles seront "
            "petites. Pensez à répartir l'activité sur deux dossiers (deux pages)."
        )
    # Les polices intégrées (Helvetica) ne connaissent que les caractères
    # d'Europe de l'Ouest : un Ş, Ł ou ễ s'afficherait comme un carré.
    texts = " ".join([activity.title, activity.description, activity.domaine,
                      activity.competences, activity.classe, activity.periode])
    missing = sorted({ch for ch in texts if not _printable(ch)})
    if missing:
        warn(
            f"« {name} » : caractère(s) {' '.join(missing)} non disponible(s) dans la "
            "police du journal (affiché(s) comme un carré). Vérifiez le PDF."
        )


def _printable(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée du script console. Renvoie un code de sortie."""
    args = build_parser().parse_args(argv)
    try:
        out = run(
            paths=args.paths,
            out_path=args.out,
            config_dir=args.config,
            cover_path=args.cover,
        )
    except PermissionError:
        print(
            f"Erreur : impossible d'écrire « {args.out} » — le fichier est "
            "probablement ouvert dans un lecteur PDF. Fermez-le et relancez.",
            file=sys.stderr,
        )
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Erreur : impossible d'écrire le PDF ({args.out}) : {exc}", file=sys.stderr)
        return 1

    print(f"PDF généré : {out}")
    return 0
