"""Calcul du recadrage d'une photo pour qu'elle remplisse exactement sa case.

Règle d'or : **une photo n'est jamais déformée**. Le recadrage produit toujours
exactement le ratio de la case ; c'est la mosaïque (:mod:`journal.layout.justified`)
qui garantit que ce recadrage reste faible (≤ ``max_crop_ratio``).

Où couper ? On essaie plusieurs positions de la fenêtre conservée et on garde celle
qui obtient le meilleur score :

1. **garder les têtes entières** (de très loin le critère le plus important) ;
2. **garder le contenu** (contours d'un livre, d'un dessin…) plutôt que du vide ;
3. à défaut d'indice, une **position par défaut** : pour un rognage vertical, on
   coupe surtout en bas (les têtes sont en haut des photos), pour un rognage
   horizontal, on coupe autant à gauche qu'à droite.
"""

from __future__ import annotations

import warnings

from journal.models import CropBox, PhotoInfo, Rect

#: Part du rognage vertical prise en HAUT de la photo quand rien d'autre ne guide
#: (0.25 → on retire 1/4 en haut et 3/4 en bas : on protège les têtes).
DEFAULT_TOP_SHARE = 0.25
#: Nombre de positions essayées pour la fenêtre conservée.
_CANDIDATES = 41
#: Poids des critères du score.
_W_FACES = 10.0     # part des têtes conservée
_W_CONTENT = 1.0    # part du contenu (contours) conservée
_W_DEFAULT = 0.05   # écart à la position par défaut (départage seulement)
_W_TOP = 0.10       # aversion à couper le HAUT (sans visage détecté, les têtes
                    # d'enfants sont presque toujours dans le haut de la photo)


def compute_crop(photo: PhotoInfo, target_ratio: float, max_crop_ratio: float = 1.0) -> CropBox:
    """Renvoie la zone à conserver pour que ``photo`` ait exactement ``target_ratio``.

    Args:
        photo: Photo analysée (dimensions, têtes, profils de contenu).
        target_ratio: Ratio largeur/hauteur de la case à remplir.
        max_crop_ratio: Rognage normalement attendu au maximum. Il est **indicatif** :
            s'il fallait rogner davantage, on rogne quand même plutôt que de
            déformer la photo (la mosaïque évite ce cas).

    Returns:
        Un :class:`~journal.models.CropBox` (fractions 0..1) de ratio exact.
    """
    photo_ratio = photo.ratio
    if photo_ratio <= 0 or target_ratio <= 0:
        return CropBox()

    if abs(photo_ratio - target_ratio) / target_ratio < 1e-6:
        return CropBox()  # déjà au bon format

    faces = photo.faces or ([photo.saliency_box] if photo.saliency_box else [])
    if photo_ratio > target_ratio:
        # Photo trop large → on garde une bande verticale (on rogne gauche/droite).
        keep = target_ratio / photo_ratio
        _check_budget(keep, max_crop_ratio)
        x = _best_offset(keep, faces, photo.content_cols, axis="x", default_share=0.5)
        return CropBox(x=x, y=0.0, w=keep, h=1.0)
    # Photo trop haute → on garde une bande horizontale (on rogne haut/bas).
    keep = photo_ratio / target_ratio
    _check_budget(keep, max_crop_ratio)
    y = _best_offset(keep, faces, photo.content_rows, axis="y", default_share=DEFAULT_TOP_SHARE)
    return CropBox(x=0.0, y=y, w=1.0, h=keep)


def _check_budget(keep: float, max_crop_ratio: float) -> None:
    """Signale (sans bloquer) un rognage supérieur au plafond prévu."""
    if 1.0 - keep > max_crop_ratio + 1e-6:
        warnings.warn(
            f"Rognage de {100 * (1 - keep):.0f} % (plafond {100 * max_crop_ratio:.0f} %)",
            stacklevel=3,
        )


def _best_offset(
    keep: float,
    faces: list[Rect],
    profile: list[float] | None,
    axis: str,
    default_share: float,
) -> float:
    """Meilleure position (0..1-keep) d'une fenêtre de taille ``keep`` sur un axe."""
    slack = 1.0 - keep
    if slack <= 0:
        return 0.0
    default = slack * default_share
    best_offset, best_score = default, float("-inf")
    for k in range(_CANDIDATES):
        offset = slack * k / (_CANDIDATES - 1)
        score = (
            _W_FACES * _faces_kept(faces, offset, offset + keep, axis)
            + _W_CONTENT * _profile_kept(profile, offset, offset + keep)
            - _W_DEFAULT * abs(offset - default) / slack
            - (_W_TOP * offset / slack if axis == "y" else 0.0)
        )
        if score > best_score:
            best_offset, best_score = offset, score
    return best_offset


def _faces_kept(faces: list[Rect], a: float, b: float, axis: str) -> float:
    """Part (0..1) de la surface des têtes comprise dans la fenêtre ``[a, b]``."""
    total = kept = 0.0
    for f in faces:
        lo, size = (f.x, f.w) if axis == "x" else (f.y, f.h)
        area = f.w * f.h
        if size <= 0 or area <= 0:
            continue
        inside = max(0.0, min(b, lo + size) - max(a, lo)) / size
        total += area
        kept += area * inside
    return kept / total if total > 0 else 0.0


def _profile_kept(profile: list[float] | None, a: float, b: float) -> float:
    """Somme d'un profil normalisé sur la fenêtre ``[a, b]`` (cases fractionnaires)."""
    if not profile:
        return 0.0
    n = len(profile)
    total = 0.0
    for i, value in enumerate(profile):
        lo, hi = i / n, (i + 1) / n
        overlap = max(0.0, min(b, hi) - max(a, lo))
        total += value * overlap * n
    return total
