"""Calcul d'un recadrage pour faire tenir une photo dans un ratio cible.

Contraintes :
- la surface retirée ne doit pas dépasser ``max_crop_ratio`` (15 % par défaut) ;
- la zone importante (:func:`journal.imaging.saliency.detect_salient_box`) doit
  être préservée autant que possible.
"""

from __future__ import annotations

from journal.models import CropBox, PhotoInfo


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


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
    photo_ratio = photo.ratio
    if photo_ratio <= 0 or target_ratio <= 0:
        return CropBox()

    keep_w, keep_h = 1.0, 1.0
    if photo_ratio >= target_ratio:
        # Photo plus large que la cellule : on rogne la largeur (« cover »).
        keep_w = target_ratio / photo_ratio
        if (1.0 - keep_w) > max_crop_ratio:
            keep_w = 1.0 - max_crop_ratio
    else:
        # Photo plus haute que la cellule : on rogne la hauteur.
        keep_h = photo_ratio / target_ratio
        if (1.0 - keep_h) > max_crop_ratio:
            keep_h = 1.0 - max_crop_ratio

    # Centre la fenêtre conservée sur la zone importante, sinon au centre.
    if photo.saliency_box is not None:
        cx = photo.saliency_box.x + photo.saliency_box.w / 2.0
        cy = photo.saliency_box.y + photo.saliency_box.h / 2.0
    else:
        cx = cy = 0.5

    x = _clamp(cx - keep_w / 2.0, 0.0, 1.0 - keep_w)
    y = _clamp(cy - keep_h / 2.0, 0.0, 1.0 - keep_h)
    return CropBox(x=x, y=y, w=keep_w, h=keep_h)


def crop_cost(crop: CropBox, photo: PhotoInfo) -> float:
    """Coût d'un recadrage : surface retirée + pénalité si la zone importante est entamée."""
    cost = crop.removed_ratio()
    box = photo.saliency_box
    if box is None:
        return cost

    # Pénalise la part de la zone importante qui tomberait hors de la fenêtre conservée.
    inter_x0 = max(crop.x, box.x)
    inter_y0 = max(crop.y, box.y)
    inter_x1 = min(crop.x + crop.w, box.x + box.w)
    inter_y1 = min(crop.y + crop.h, box.y + box.h)
    inter = max(0.0, inter_x1 - inter_x0) * max(0.0, inter_y1 - inter_y0)
    box_area = box.w * box.h
    if box_area > 0:
        kept = inter / box_area
        cost += 2.0 * (1.0 - kept)  # forte pénalité si un visage est coupé
    return cost
