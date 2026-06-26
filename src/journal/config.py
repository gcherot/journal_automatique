"""Chargement et représentation de la configuration (page + thème).

Les fichiers ``config/page.toml`` et ``config/theme.toml`` sont lus avec la
bibliothèque standard :mod:`tomllib` (Python ≥ 3.11) et exposés sous forme de
dataclasses typées, afin que le reste du code ne manipule jamais de dictionnaires
bruts.
"""

from __future__ import annotations

import tomllib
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


def _read_toml(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _zone_to_rect(zone: dict) -> Rect:
    return Rect(zone["x_mm"], zone["y_mm"], zone["width_mm"], zone["height_mm"])


def load_page_config(path: Path) -> PageConfig:
    """Charge ``page.toml`` et renvoie un :class:`PageConfig`."""
    data = _read_toml(path)
    zones = data["zones"]
    photos = data["photos"]
    return PageConfig(
        width_mm=data["page"]["width_mm"],
        height_mm=data["page"]["height_mm"],
        title_zone=_zone_to_rect(zones["title"]),
        description_zone=_zone_to_rect(zones["description"]),
        photos_zone=_zone_to_rect(zones["photos"]),
        gutter_mm=photos["gutter_mm"],
        max_crop_ratio=photos["max_crop_ratio"],
        corner_radius_mm=photos.get("corner_radius_mm", 0.0),
    )


def load_theme_config(path: Path) -> ThemeConfig:
    """Charge ``theme.toml`` et renvoie un :class:`ThemeConfig`."""
    data = _read_toml(path)
    fonts = data["fonts"]
    sizes = fonts["sizes"]
    photo = data.get("photo", {})
    return ThemeConfig(
        title_family=fonts["title_family"],
        body_family=fonts["body_family"],
        title_pt=sizes["title_pt"],
        description_pt=sizes["description_pt"],
        caption_pt=sizes["caption_pt"],
        colors=dict(data["colors"]),
        photo_border_mm=photo.get("border_mm", 0.0),
        photo_shadow=photo.get("shadow", False),
    )


def load_config(config_dir: Path) -> Config:
    """Charge la configuration complète depuis un dossier ``config/``."""
    return Config(
        page=load_page_config(config_dir / "page.toml"),
        theme=load_theme_config(config_dir / "theme.toml"),
    )
