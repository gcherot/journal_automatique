"""Tests de la mosaïque justifiée (`journal.layout.justified`)."""

from __future__ import annotations

from journal.layout.justified import pack_justified

from tests.conftest import make_photos


def test_places_all_photos(photo_region) -> None:
    """Toutes les photos reçoivent un rectangle."""
    photos = make_photos([(1600, 900), (900, 1600), (1200, 1200)] * 3)  # 9
    placed = pack_justified(photos, photo_region)
    assert len(placed) == len(photos)
    assert {p.path for p in placed} == {p.path for p in photos}


def test_stays_inside_region(photo_region) -> None:
    """Aucun rectangle ne déborde de la zone photos."""
    photos = make_photos([(1600, 900)] * 18)
    placed = pack_justified(photos, photo_region)
    r = photo_region
    for p in placed:
        assert p.rect_mm.x >= r.left_mm - 1e-6
        assert p.rect_mm.y >= r.top_mm - 1e-6
        assert p.rect_mm.x + p.rect_mm.w <= r.right_mm + 1e-6
        assert p.rect_mm.y + p.rect_mm.h <= r.bottom_mm + 1e-6


def test_crop_within_limit(photo_region) -> None:
    """Les recadrages respectent le budget de 15 %."""
    photos = make_photos([(1600, 900), (900, 1600), (1200, 1200)] * 4)  # 12
    placed = pack_justified(photos, photo_region)
    for p in placed:
        assert p.crop.removed_ratio() <= photo_region.max_crop_ratio + 1e-9


def test_rows_fill_width(photo_region) -> None:
    """Les photos d'une même rangée s'étendent bord à bord sur la largeur utile."""
    photos = make_photos([(1600, 900)] * 9)
    placed = pack_justified(photos, photo_region)
    # Regroupe par ordonnée (rangées) et vérifie qu'une rangée atteint le bord droit.
    rows: dict[int, list] = {}
    for p in placed:
        rows.setdefault(round(p.rect_mm.y), []).append(p)
    reached_right = any(
        abs(max(p.rect_mm.x + p.rect_mm.w for p in row) - photo_region.right_mm) < 0.5
        for row in rows.values()
    )
    assert reached_right


def test_empty_photos(photo_region) -> None:
    assert pack_justified([], photo_region) == []
