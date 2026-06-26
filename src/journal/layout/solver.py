"""Affectation des photos aux cellules et ajustement des tailles.

Pour un gabarit donné :
- affecte chaque photo à une cellule (l'ordre des photos peut changer) en cherchant
  à faire correspondre orientations et ratios ;
- convertit les cellules fractionnaires en rectangles millimétriques dans la zone
  photos ;
- calcule pour chaque photo le recadrage (≤ ``max_crop_ratio``) nécessaire ;
- applique les gouttières.

Produit un :class:`CandidateLayout` non encore noté.
"""

from __future__ import annotations

from dataclasses import dataclass

from journal.config import PageConfig
from journal.layout.template import Template
from journal.models import PhotoInfo, PlacedPhoto


@dataclass
class CandidateLayout:
    """Résultat brut du solver pour un gabarit (avant scoring)."""

    template_id: str
    placed: list[PlacedPhoto]


def solve(
    template: Template,
    photos: list[PhotoInfo],
    page: PageConfig,
) -> CandidateLayout:
    """Affecte les photos aux cellules d'un gabarit et calcule rects + recadrages.

    Args:
        template: Gabarit à instancier.
        photos: Photos analysées à placer.
        page: Configuration de page (zone photos, gouttières, seuil de crop).

    Returns:
        Un :class:`CandidateLayout` prêt à être noté par ``scoring``.
    """
    ...


def _assign_photos_to_cells(
    template: Template,
    photos: list[PhotoInfo],
) -> dict[str, PhotoInfo]:
    """Choisit la meilleure affectation photo→cellule (orientation/ratio)."""
    ...
