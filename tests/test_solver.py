"""Tests du solver de mise en page (`journal.layout.solver`)."""

from __future__ import annotations

from journal.layout.solver import solve

from tests.conftest import make_photos


def test_solve_places_all_photos(page_config, templates_by_count) -> None:
    """Toutes les photos d'une activité reçoivent un rectangle."""
    template = templates_by_count[9][0]
    photos = make_photos([(1600, 900)] * 9)
    candidate = solve(template, photos, page_config)
    assert len(candidate.placed) == 9
    # Chaque photo source est utilisée exactement une fois.
    assert {p.path for p in candidate.placed} == {p.path for p in photos}


def test_solve_stays_inside_photo_zone(page_config, templates_by_count) -> None:
    """Aucun rectangle ne déborde de la zone photos."""
    template = templates_by_count[10][0]
    photos = make_photos([(1600, 900)] * 10)
    candidate = solve(template, photos, page_config)
    z = page_config.photos_zone
    for p in candidate.placed:
        assert p.rect_mm.x >= z.x - 1e-6
        assert p.rect_mm.y >= z.y - 1e-6
        assert p.rect_mm.x + p.rect_mm.w <= z.x + z.w + 1e-6
        assert p.rect_mm.y + p.rect_mm.h <= z.y + z.h + 1e-6


def test_solve_crop_within_limit(page_config, templates_by_count) -> None:
    """Les recadrages calculés respectent le seuil de 15 %."""
    template = templates_by_count[9][0]
    photos = make_photos([(1600, 900), (900, 1600), (1200, 1200)] * 3)
    candidate = solve(template, photos, page_config)
    for p in candidate.placed:
        assert p.crop.removed_ratio() <= page_config.max_crop_ratio + 1e-9
