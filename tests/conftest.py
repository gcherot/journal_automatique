"""Fixtures partagées par les tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from journal.imaging.analyze import classify_orientation
from journal.models import PhotoInfo

_REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def config():
    """Configuration complète (page + thème) du dépôt."""
    from journal.config import load_config

    return load_config(_REPO_ROOT / "config")


@pytest.fixture()
def photo_region(config):
    """Zone photos (en « L ») issue de la configuration par défaut."""
    return config.page.photos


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
