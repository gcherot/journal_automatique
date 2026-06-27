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
class HeaderConfig:
    """Géométrie de l'en-tête (encadré domaine/compétences, classe, période)."""

    box: Rect
    domaine_x_mm: float
    domaine_y_mm: float
    domaine_w_mm: float
    competences_x_mm: float
    competences_y_mm: float
    competences_w_mm: float
    classe_x_mm: float
    classe_y_mm: float
    classe_w_mm: float
    periode_x_mm: float  # bord droit d'ancrage (texte aligné à droite)
    periode_y_mm: float


@dataclass(frozen=True)
class PhotoRegionConfig:
    """Zone photos en « L » et paramètres de la mosaïque."""

    top_mm: float
    bottom_mm: float
    left_mm: float
    right_mm: float
    text_right_mm: float
    text_bottom_mm: float
    gutter_mm: float
    max_crop_ratio: float
    corner_radius_mm: float


@dataclass(frozen=True)
class FooterConfig:
    """Pied de page (numéro de page centré en bas)."""

    show_page_number: bool
    margin_bottom_mm: float  # distance entre le bas de page et la ligne de base


@dataclass(frozen=True)
class PageConfig:
    """Géométrie de la page et zones fixes (en millimètres)."""

    width_mm: float
    height_mm: float
    header: HeaderConfig
    intro: Rect  # colonne de texte (x, y, width ; hauteur dynamique)
    photos: PhotoRegionConfig
    footer: FooterConfig


@dataclass(frozen=True)
class ThemeConfig:
    """Identité visuelle : polices, tailles et couleurs."""

    title_family: str
    body_family: str
    sizes: dict[str, float]  # clés : domaine, competences, classe, periode, lead, body…
    colors: dict[str, str]
    photo_border_mm: float
    photo_shadow: bool
    header_corner_radius_mm: float

    def size(self, role: str, default: float = 11.0) -> float:
        """Taille de police (pt) associée à un rôle (``f"{role}_pt"``)."""
        return self.sizes.get(f"{role}_pt", default)


@dataclass(frozen=True)
class Config:
    """Configuration agrégée (page + thème)."""

    page: PageConfig
    theme: ThemeConfig


def _read_toml(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def load_page_config(path: Path) -> PageConfig:
    """Charge ``page.toml`` et renvoie un :class:`PageConfig`."""
    data = _read_toml(path)
    h = data["header"]
    header = HeaderConfig(
        box=Rect(h["box_x_mm"], h["box_y_mm"], h["box_w_mm"], h["box_h_mm"]),
        domaine_x_mm=h["domaine_x_mm"],
        domaine_y_mm=h["domaine_y_mm"],
        domaine_w_mm=h["domaine_w_mm"],
        competences_x_mm=h["competences_x_mm"],
        competences_y_mm=h["competences_y_mm"],
        competences_w_mm=h["competences_w_mm"],
        classe_x_mm=h["classe_x_mm"],
        classe_y_mm=h["classe_y_mm"],
        classe_w_mm=h["classe_w_mm"],
        periode_x_mm=h["periode_x_mm"],
        periode_y_mm=h["periode_y_mm"],
    )
    intro = data["intro"]
    p = data["photos"]
    photos = PhotoRegionConfig(
        top_mm=p["top_mm"],
        bottom_mm=p["bottom_mm"],
        left_mm=p["left_mm"],
        right_mm=p["right_mm"],
        text_right_mm=p["text_right_mm"],
        text_bottom_mm=p["text_bottom_mm"],
        gutter_mm=p["gutter_mm"],
        max_crop_ratio=p["max_crop_ratio"],
        corner_radius_mm=p.get("corner_radius_mm", 0.0),
    )
    f = data.get("footer", {})
    footer = FooterConfig(
        show_page_number=f.get("show_page_number", True),
        margin_bottom_mm=f.get("margin_bottom_mm", 8.0),
    )
    return PageConfig(
        width_mm=data["page"]["width_mm"],
        height_mm=data["page"]["height_mm"],
        header=header,
        intro=Rect(intro["x_mm"], intro["y_mm"], intro["width_mm"], 0.0),
        photos=photos,
        footer=footer,
    )


def load_theme_config(path: Path) -> ThemeConfig:
    """Charge ``theme.toml`` et renvoie un :class:`ThemeConfig`."""
    data = _read_toml(path)
    fonts = data["fonts"]
    photo = data.get("photo", {})
    header = data.get("header", {})
    return ThemeConfig(
        title_family=fonts["title_family"],
        body_family=fonts["body_family"],
        sizes=dict(fonts.get("sizes", {})),
        colors=dict(data["colors"]),
        photo_border_mm=photo.get("border_mm", 0.0),
        photo_shadow=photo.get("shadow", False),
        header_corner_radius_mm=header.get("corner_radius_mm", 3.0),
    )


def load_config(config_dir: Path) -> Config:
    """Charge la configuration complète depuis un dossier ``config/``."""
    return Config(
        page=load_page_config(config_dir / "page.toml"),
        theme=load_theme_config(config_dir / "theme.toml"),
    )
