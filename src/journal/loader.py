"""Chargement d'une activité depuis son dossier.

Un dossier d'activité contient :
- ``activite.toml`` : ``titre``, ``description`` (et éventuellement ``photos_dir``) ;
- un sous-dossier de photos (``photos/`` par défaut).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from journal.models import Activity

#: Extensions d'images reconnues dans le dossier de photos.
SUPPORTED_IMAGE_SUFFIXES: frozenset[str] = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".heic"}
)


def load_activity(activity_dir: Path) -> Activity:
    """Lit un dossier d'activité et renvoie une :class:`Activity`.

    Args:
        activity_dir: Dossier contenant ``activite.toml`` et les photos.

    Returns:
        L'activité chargée (titre, description, chemins des photos).

    Raises:
        FileNotFoundError: Si ``activite.toml`` est absent.
        ValueError: Si le titre est manquant ou si aucune photo n'est trouvée.
    """
    activity_dir = activity_dir.resolve()
    toml_path = activity_dir / "activite.toml"
    if not toml_path.is_file():
        raise FileNotFoundError(f"Fichier d'activité introuvable : {toml_path}")

    with open(toml_path, "rb") as fh:
        data = tomllib.load(fh)

    title = str(data.get("titre", "")).strip()
    if not title:
        raise ValueError(f"Le champ 'titre' est manquant dans {toml_path}")
    description = str(data.get("description", "")).strip()

    photos_dirname = data.get("photos_dir", "photos")
    photos_dir = activity_dir / photos_dirname
    photo_paths = _find_photos(photos_dir)
    if not photo_paths:
        raise ValueError(f"Aucune photo trouvée dans {photos_dir}")

    return Activity(
        title=title,
        description=description,
        photo_paths=photo_paths,
        source_dir=activity_dir,
        domaine=str(data.get("domaine", "")).strip(),
        competences=str(data.get("competences", "")).strip(),
        classe=str(data.get("classe", "")).strip(),
        periode=str(data.get("periode", "")).strip(),
    )


def _find_photos(photos_dir: Path) -> list[Path]:
    """Liste, triée, les fichiers image valides d'un dossier."""
    if not photos_dir.is_dir():
        return []
    return sorted(
        p
        for p in photos_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES
    )
