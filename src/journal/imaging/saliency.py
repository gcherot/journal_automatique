"""Détection de la zone importante d'une photo.

Combine deux signaux pour éviter de recadrer les éléments importants :
- détection de visages (OpenCV) ;
- carte de saillance / point d'intérêt (smartcrop ou saillance OpenCV).

Le résultat est une boîte en fractions (0..1) de l'image, à préserver lors du
recadrage.
"""

from __future__ import annotations

from pathlib import Path

from journal.models import Rect


def detect_salient_box(path: Path) -> Rect | None:
    """Renvoie la zone importante d'une photo, ou ``None`` si indéterminée.

    Args:
        path: Chemin de l'image.

    Returns:
        Un :class:`~journal.models.Rect` en fractions (0..1), ou ``None``.
    """
    ...


def detect_faces(path: Path) -> list[Rect]:
    """Détecte les visages et renvoie leurs boîtes en fractions (0..1)."""
    ...
