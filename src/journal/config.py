"""Chargement et représentation de la configuration (page + thème).

Les fichiers ``config/page.toml`` et ``config/theme.toml`` sont lus avec la
bibliothèque standard :mod:`tomllib` (Python ≥ 3.11) et exposés sous forme de
dataclasses typées, afin que le reste du code ne manipule jamais de dictionnaires
bruts.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from journal.models import Rect


@dataclass(frozen=True)
class PageConfig:
    """Géométrie de la page et zones fixes (en millimètres)."""

    width_mm: float
    height_mm: float
    title_zone: Rect
    description_zone: Rect
    photos_zone: Rect
    gutter_mm: float
    max_crop_ratio: float
    corner_radius_mm: float


@dataclass(frozen=True)
class ThemeConfig:
    """Identité visuelle : polices, tailles et couleurs."""

    title_family: str
    body_family: str
    title_pt: float
    description_pt: float
    caption_pt: float
    colors: dict[str, str]
    photo_border_mm: float
    photo_shadow: bool


@dataclass(frozen=True)
class Config:
    """Configuration agrégée (page + thème)."""

    page: PageConfig
    theme: ThemeConfig


def load_page_config(path: Path) -> PageConfig:
    """Charge ``page.toml`` et renvoie un :class:`PageConfig`."""
    ...


def load_theme_config(path: Path) -> ThemeConfig:
    """Charge ``theme.toml`` et renvoie un :class:`ThemeConfig`."""
    ...


def load_config(config_dir: Path) -> Config:
    """Charge la configuration complète depuis un dossier ``config/``."""
    ...
