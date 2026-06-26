"""Mesure des photos : dimensions, orientation, EXIF.

S'appuie sur Pillow pour ouvrir les images et corriger l'orientation EXIF avant
toute mesure, puis délègue à :mod:`journal.imaging.saliency` pour la zone importante.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

from journal.imaging.saliency import detect_salient_box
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
    with Image.open(path) as img:
        # Corrige l'orientation EXIF pour que width/height soient « vus à l'écran ».
        img = ImageOps.exif_transpose(img)
        width_px, height_px = img.size

    saliency_box = detect_salient_box(path) if detect_saliency else None
    return PhotoInfo(
        path=path,
        width_px=width_px,
        height_px=height_px,
        orientation=classify_orientation(width_px, height_px),
        saliency_box=saliency_box,
    )


def analyze_all(paths: list[Path], detect_saliency: bool = True) -> list[PhotoInfo]:
    """Analyse une liste de photos (l'ordre d'entrée est conservé)."""
    return [analyze_photo(p, detect_saliency=detect_saliency) for p in paths]


def classify_orientation(width_px: int, height_px: int) -> Orientation:
    """Déduit l'orientation à partir des dimensions en pixels."""
    if height_px <= 0:
        return Orientation.SQUARE
    ratio = width_px / height_px
    if abs(ratio - 1.0) <= SQUARE_TOLERANCE:
        return Orientation.SQUARE
    return Orientation.LANDSCAPE if ratio > 1.0 else Orientation.PORTRAIT
