"""Chargement d'une activité depuis son dossier.

Un dossier d'activité contient :
- ``activite.toml`` : ``titre``, ``description`` (et éventuellement ``photos_dir``) ;
- un sous-dossier de photos (``photos/`` par défaut).
"""

from __future__ import annotations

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
    ...


def _find_photos(photos_dir: Path) -> list[Path]:
    """Liste, triée, les fichiers image valides d'un dossier."""
    ...
