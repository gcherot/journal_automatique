"""Mesure des photos : dimensions, orientation, EXIF.

S'appuie sur Pillow pour ouvrir les images et corriger l'orientation EXIF avant
toute mesure, puis délègue à :mod:`journal.imaging.saliency` pour la zone importante.
"""

from __future__ import annotations

from pathlib import Path

from journal.models import Orientation, PhotoInfo

#: Tolérance autour de 1.0 en deçà de laquelle une photo est considérée carrée.
SQUARE_TOLERANCE: float = 0.05


def analyze_photo(path: Path, detect_saliency: bool = True) -> PhotoInfo:
    """Analyse une photo et renvoie ses caractéristiques.

    Args:
        path: Chemin de l'image.
        detect_saliency: Si vrai, calcule aussi la zone importante.

    Returns:
        Un :class:`~journal.models.PhotoInfo`.
    """
    ...


def analyze_all(paths: list[Path], detect_saliency: bool = True) -> list[PhotoInfo]:
    """Analyse une liste de photos (l'ordre d'entrée est conservé)."""
    ...


def classify_orientation(width_px: int, height_px: int) -> Orientation:
    """Déduit l'orientation à partir des dimensions en pixels."""
    ...
