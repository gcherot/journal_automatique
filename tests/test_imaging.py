"""Tests de l'analyse et du recadrage des photos (`journal.imaging`)."""

from __future__ import annotations

from journal.imaging.crop import compute_crop
from journal.imaging.analyze import classify_orientation
from journal.models import Orientation, PhotoInfo


def test_classify_orientation_landscape() -> None:
    assert classify_orientation(1600, 900) is Orientation.LANDSCAPE


def test_classify_orientation_portrait() -> None:
    assert classify_orientation(900, 1600) is Orientation.PORTRAIT


def test_classify_orientation_square() -> None:
    assert classify_orientation(1000, 1000) is Orientation.SQUARE


def _photo(w: int, h: int) -> PhotoInfo:
    return PhotoInfo(
        path="x.jpg",  # type: ignore[arg-type]
        width_px=w,
        height_px=h,
        orientation=classify_orientation(w, h),
    )


def test_crop_respects_max_ratio() -> None:
    """Le recadrage ne doit jamais retirer plus que le seuil autorisé."""
    # Photo paysage 16:9 forcée dans une cellule portrait : recadrage important requis.
    photo = _photo(1600, 900)
    crop = compute_crop(photo, target_ratio=0.7, max_crop_ratio=0.15)
    assert crop.removed_ratio() <= 0.15 + 1e-9


def test_crop_none_when_ratio_matches() -> None:
    """Aucune surface retirée si le ratio cible égale celui de la photo."""
    photo = _photo(1600, 900)
    crop = compute_crop(photo, target_ratio=1600 / 900, max_crop_ratio=0.15)
    assert crop.removed_ratio() < 1e-6
