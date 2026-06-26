"""Fixtures partagées par les tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from journal.imaging.analyze import classify_orientation
from journal.models import PhotoInfo

_REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def page_config():
    """Configuration de page par défaut du dépôt."""
    from journal.config import load_page_config

    return load_page_config(_REPO_ROOT / "config" / "page.toml")


@pytest.fixture()
def templates_by_count():
    """Gabarits livrés dans ``templates/``."""
    from journal.layout.template import load_templates

    return load_templates(_REPO_ROOT / "templates")


def make_photos(specs: list[tuple[int, int]]) -> list[PhotoInfo]:
    """Construit des :class:`PhotoInfo` synthétiques (sans fichier réel)."""
    return [
        PhotoInfo(
            path=Path(f"p{i}.jpg"),
            width_px=w,
            height_px=h,
            orientation=classify_orientation(w, h),
        )
        for i, (w, h) in enumerate(specs)
    ]
