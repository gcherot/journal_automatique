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

import math
from dataclasses import dataclass

from journal.config import PageConfig
from journal.imaging.crop import compute_crop
from journal.layout.template import Cell, Template
from journal.models import Orientation, PhotoInfo, PlacedPhoto, Rect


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
    zone = page.photos_zone
    half_gutter = page.gutter_mm / 2.0

    cell_rects = {cell.id: _cell_to_mm(cell, zone, half_gutter) for cell in template.cells}
    assignment = _assign_photos_to_cells(template, photos, cell_rects)

    placed: list[PlacedPhoto] = []
    for cell in template.cells:
        photo = assignment.get(cell.id)
        if photo is None:
            continue
        rect = cell_rects[cell.id]
        crop = compute_crop(photo, rect.ratio, page.max_crop_ratio)
        placed.append(PlacedPhoto(path=photo.path, rect_mm=rect, crop=crop))

    return CandidateLayout(template_id=template.id, placed=placed)


def _cell_to_mm(cell: Cell, zone: Rect, half_gutter: float) -> Rect:
    """Convertit une cellule fractionnaire en rectangle mm, gouttière déduite."""
    x = zone.x + cell.x * zone.w + half_gutter
    y = zone.y + cell.y * zone.h + half_gutter
    w = cell.w * zone.w - 2 * half_gutter
    h = cell.h * zone.h - 2 * half_gutter
    return Rect(x, y, max(w, 0.0), max(h, 0.0))


def _orientation_of_ratio(ratio: float) -> Orientation:
    if abs(ratio - 1.0) <= 0.05:
        return Orientation.SQUARE
    return Orientation.LANDSCAPE if ratio > 1.0 else Orientation.PORTRAIT


def _pair_cost(cell: Cell, rect: Rect, photo: PhotoInfo) -> float:
    """Coût d'affecter ``photo`` à ``cell`` : écart de ratio + désaccord d'orientation."""
    # Écart de ratio (en log pour être symétrique).
    cost = abs(math.log((photo.ratio or 1.0) / (rect.ratio or 1.0)))
    # Désaccord avec l'orientation préférée de la cellule.
    prefer = cell.prefer
    if prefer in ("portrait", "landscape", "square"):
        if photo.orientation.value != prefer:
            cost += 0.75
    else:
        # Cellule "any" : on encourage juste la cohérence avec sa forme réelle.
        if photo.orientation != _orientation_of_ratio(rect.ratio):
            cost += 0.2
    return cost


def _assign_photos_to_cells(
    template: Template,
    photos: list[PhotoInfo],
    cell_rects: dict[str, Rect],
) -> dict[str, PhotoInfo]:
    """Choisit une affectation photo→cellule (gloutonne, par coût croissant).

    L'ordre des photos n'a pas d'importance : on retient à chaque étape la paire
    (cellule, photo) encore libre de coût minimal jusqu'à épuisement.
    """
    pairs: list[tuple[float, str, int]] = []
    for cell in template.cells:
        rect = cell_rects[cell.id]
        for idx, photo in enumerate(photos):
            pairs.append((_pair_cost(cell, rect, photo), cell.id, idx))
    pairs.sort(key=lambda t: t[0])

    assignment: dict[str, PhotoInfo] = {}
    used_photos: set[int] = set()
    for _cost, cell_id, idx in pairs:
        if cell_id in assignment or idx in used_photos:
            continue
        assignment[cell_id] = photos[idx]
        used_photos.add(idx)
        if len(used_photos) == len(photos):
            break
    return assignment
