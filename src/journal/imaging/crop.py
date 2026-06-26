"""Calcul d'un recadrage pour faire tenir une photo dans un ratio cible.

Contraintes :
- la surface retirée ne doit pas dépasser ``max_crop_ratio`` (15 % par défaut) ;
- la zone importante (:func:`journal.imaging.saliency.detect_salient_box`) doit
  être préservée autant que possible.
"""

from __future__ import annotations

from journal.models import CropBox, PhotoInfo


def compute_crop(
    photo: PhotoInfo,
    target_ratio: float,
    max_crop_ratio: float,
) -> CropBox:
    """Calcule le recadrage amenant ``photo`` au ``target_ratio`` souhaité.

    Le recadrage est centré sur la zone importante quand elle est connue, et
    plafonné à ``max_crop_ratio`` de surface retirée. Si le ratio cible exige un
    recadrage trop important, on s'arrête au plafond (le rendu pourra alors laisser
    une légère marge plutôt que de couper un élément clé).

    Args:
        photo: Photo analysée (dimensions, zone importante).
        target_ratio: Ratio largeur/hauteur visé par la cellule.
        max_crop_ratio: Part maximale de surface autorisée au recadrage (0..1).

    Returns:
        Un :class:`~journal.models.CropBox` (fractions 0..1).
    """
    ...


def crop_cost(crop: CropBox, photo: PhotoInfo) -> float:
    """Coût d'un recadrage : surface retirée + pénalité si la zone importante est entamée."""
    ...
