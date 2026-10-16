"""Tests du moteur de layout : encadré à hauteur variable, mesure de texte."""

from __future__ import annotations

from pathlib import Path

from journal import textfit
from journal.layout.engine import build_page_layout
from journal.models import Activity
from tests.conftest import make_photos


def _activity(competences: str) -> Activity:
    return Activity(
        title="Une accroche.",
        description="Une description courte.",
        photo_paths=[],
        source_dir=Path("."),
        domaine="Explorer le monde.",
        competences=competences,
    )


def test_header_box_height_grows_with_competences(config) -> None:
    """L'encadré d'en-tête est plus haut quand le texte des compétences est plus long."""
    photos = make_photos([(1600, 900)] * 6)
    short = build_page_layout(_activity("Explorer la matière."), photos, config)
    long = build_page_layout(
        _activity(
            "Construire des savoirs et savoir-faire. Explorer la matière, "
            "utiliser et manipuler des objets, observer, comparer et classer."
        ),
        photos,
        config,
    )
    h_short = short.panels[0].rect_mm.h
    h_long = long.panels[0].rect_mm.h
    assert h_long > h_short > 0


def test_text_height_increases_with_more_lines() -> None:
    one = textfit.text_height_mm("Un court texte.", "Helvetica", 11.0, 80.0)
    many = textfit.text_height_mm("mot " * 80, "Helvetica", 11.0, 80.0)
    assert many > one > 0


def test_long_text_never_under_photos(config, tmp_path) -> None:
    """Un texte long repousse les photos plus bas ; trop long → erreur claire."""
    import pytest

    from journal.layout.engine import build_page_layout
    from journal.models import Activity
    from tests.conftest import make_photos

    photos = make_photos([(1600, 1200)] * 6)
    act = Activity(title="Titre", description="Une phrase de description. " * 45,
                   photo_paths=[p.path for p in photos], source_dir=tmp_path)
    layout = build_page_layout(act, photos, config)
    from journal import textfit
    text_bottom = config.page.intro.y + textfit.text_height_mm(
        act.description, "Helvetica", config.theme.size("body"), config.page.intro.w)
    for cell in layout.photos:
        if cell.rect_mm.x < config.page.intro.x + config.page.intro.w:
            assert cell.rect_mm.y >= text_bottom  # photos sous la colonne de texte
    assert len(layout.photos) == 6

    act.description = "Une phrase de description. " * 200
    with pytest.raises(ValueError, match="trop long"):
        build_page_layout(act, photos, config)
