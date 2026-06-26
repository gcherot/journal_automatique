"""Tests de la sélection de gabarits (`journal.layout.selector`)."""

from __future__ import annotations

from journal.layout.selector import generate_grid_template, select_templates

from tests.conftest import make_photos


def test_select_returns_dedicated_template_for_known_count(templates_by_count) -> None:
    """Pour 9 photos, le gabarit dédié 9 est proposé."""
    photos = make_photos([(1600, 900)] * 9)
    candidates = select_templates(photos, templates_by_count)
    assert candidates
    assert any(t.photo_count == 9 for t in candidates)


def test_select_falls_back_for_unknown_count(templates_by_count) -> None:
    """Pour un nombre sans gabarit dédié, une grille de secours est générée."""
    photos = make_photos([(1600, 900)] * 7)
    candidates = select_templates(photos, templates_by_count)
    assert len(candidates) == 1
    assert candidates[0].id.endswith("auto")
    assert len(candidates[0].cells) == 7


def test_generated_grid_has_right_cell_count() -> None:
    template = generate_grid_template(13)
    assert template.photo_count == 13
    assert len(template.cells) == 13
