"""Sélection des gabarits candidats.

À partir du nombre de photos et de leurs orientations, choisit les gabarits
plausibles à soumettre au solver. Gère aussi les cas où le nombre de photos ne
correspond pas exactement à un gabarit existant (fallback vers le plus proche, ou
génération d'une grille régulière).
"""

from __future__ import annotations

import math

from journal.layout.template import Cell, Template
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
    count = len(photos)
    candidates = list(templates_by_count.get(count, []))
    if not candidates:
        # Aucun gabarit fait main : grille régulière de secours.
        candidates = [generate_grid_template(count)]
    return candidates


def generate_grid_template(photo_count: int) -> Template:
    """Génère une grille régulière de secours pour un nombre arbitraire de photos.

    Le nombre de colonnes est choisi proche de la racine carrée du nombre de photos
    pour des cellules aussi carrées que possible ; la dernière ligne, si incomplète,
    est centrée horizontalement.
    """
    n = max(1, photo_count)
    cols = max(1, round(math.sqrt(n)))
    rows = math.ceil(n / cols)
    cell_w = 1.0 / cols
    cell_h = 1.0 / rows

    cells: list[Cell] = []
    for i in range(n):
        row = i // cols
        # Nombre d'éléments sur cette ligne (la dernière peut être incomplète).
        items_in_row = min(cols, n - row * cols)
        col = i - row * cols
        # Centre la ligne incomplète.
        x_offset = (1.0 - items_in_row * cell_w) / 2.0
        cells.append(
            Cell(
                id=f"c{i}",
                x=x_offset + col * cell_w,
                y=row * cell_h,
                w=cell_w,
                h=cell_h,
                prefer="any",
            )
        )
    return Template(id=f"grid-{n:02d}-auto", photo_count=n, cells=cells)
