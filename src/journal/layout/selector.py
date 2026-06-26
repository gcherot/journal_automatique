"""Sélection des gabarits candidats.

À partir du nombre de photos et de leurs orientations, choisit les gabarits
plausibles à soumettre au solver. Gère aussi les cas où le nombre de photos ne
correspond pas exactement à un gabarit existant (fallback vers le plus proche, ou
génération d'une grille régulière).
"""

from __future__ import annotations

from journal.layout.template import Template
from journal.models import PhotoInfo


def select_templates(
    photos: list[PhotoInfo],
    templates_by_count: dict[int, list[Template]],
) -> list[Template]:
    """Renvoie les gabarits candidats pour un jeu de photos.

    Args:
        photos: Photos analysées (nombre + orientations).
        templates_by_count: Gabarits disponibles indexés par nombre de photos.

    Returns:
        Liste non vide de gabarits à évaluer (du plus prometteur au moins).
    """
    ...


def generate_grid_template(photo_count: int) -> Template:
    """Génère une grille régulière de secours pour un nombre arbitraire de photos."""
    ...
