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
    #: Ordre des photos : « chronologique » (date de prise de vue) ou « nom ».
    order: str = "chronologique"


@dataclass(frozen=True)
class FooterConfig:
    """Pied de page (numéro de page centré en bas)."""

    show_page_number: bool
    margin_bottom_mm: float  # distance entre le bas de page et la ligne de base


@dataclass(frozen=True)
class CoverConfig:
    """Géométrie de la page de couverture (en millimètres).

    Masthead en haut (école / classe / période + titre + sous-titre, séparés par
    des filets), bandeau de texte à gauche, mosaïque de photos à droite.
    """

    ecole: Rect  # (x, y, width) ; aligné à gauche
    classe: Rect  # centré sur classe.x
    periode_x_mm: float  # bord droit d'ancrage
    periode_y_mm: float
    title: Rect  # (x, y, width)
    number_gap_mm: float  # écart entre le titre et le numéro
    subtitle: Rect  # (x, y, width)
    rules_x0_mm: float
    rules_x1_mm: float
    rule_ys_mm: tuple[float, ...]  # ordonnées des filets horizontaux
    band: Rect  # bandeau de gauche
    summary: Rect  # texte du bandeau (x, y, width)
    round_cx_mm: float  # avatar rond du bandeau : centre x
    round_cy_mm: float  # centre y
    round_r_mm: float  # rayon
    logo: Rect  # emplacement du logo (haut de page) : x, y, w, h
    photos: PhotoRegionConfig


@dataclass(frozen=True)
class PageConfig:
    """Géométrie de la page et zones fixes (en millimètres)."""

    width_mm: float
    height_mm: float
    header: HeaderConfig
    intro: Rect  # colonne de texte (x, y, width ; hauteur dynamique)
    photos: PhotoRegionConfig
    footer: FooterConfig
    cover: CoverConfig


@dataclass(frozen=True)
class ThemeConfig:
    """Identité visuelle : polices, tailles et couleurs."""

    title_family: str
    body_family: str
    display_family: str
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


def read_toml(path: Path) -> dict:
    """Lit un fichier TOML en signalant clairement le fichier en cas d'erreur.

    Raises:
        FileNotFoundError: Si le fichier n'existe pas.
        ValueError: Si le fichier contient une erreur de syntaxe TOML ; le message
            précise le chemin du fichier fautif (et la ligne/colonne).
    """
    raw = Path(path).read_bytes()
    # Le Bloc-notes de Windows enregistre parfois en « UTF-8 avec BOM » ou en ANSI
    # (cp1252) : on accepte les deux pour éviter une erreur incompréhensible.
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        conseil = ""
        if "\\" in text or "hex" in str(exc).lower() or "escape" in str(exc).lower():
            conseil = (
                "\n  Astuce : pour un chemin Windows, écrivez-le entre apostrophes "
                "('C:\\Dossier') ou doublez les \\."
            )
        raise ValueError(
            f"Erreur d'écriture dans le fichier :\n  {path}\n  → {exc}\n"
            "  Vérifiez les guillemets : chaque texte doit être entre \"…\" "
            "(ou entre \"\"\"…\"\"\" s'il fait plusieurs lignes)." + conseil
        ) from exc


def load_page_config(path: Path) -> PageConfig:
    """Charge ``page.toml`` et renvoie un :class:`PageConfig`."""
    data = read_toml(path)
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
        text_bottom_mm=p.get("text_bottom_mm", p["top_mm"]),  # recalculé selon le texte
        gutter_mm=p["gutter_mm"],
        max_crop_ratio=p["max_crop_ratio"],
        corner_radius_mm=p.get("corner_radius_mm", 0.0),
        order=p.get("ordre", "chronologique"),
    )
    f = data.get("footer", {})
    footer = FooterConfig(
        show_page_number=f.get("show_page_number", True),
        margin_bottom_mm=f.get("margin_bottom_mm", 8.0),
    )
    cover = _parse_cover(data["cover"])
    return PageConfig(
        width_mm=data["page"]["width_mm"],
        height_mm=data["page"]["height_mm"],
        header=header,
        intro=Rect(intro["x_mm"], intro["y_mm"], intro["width_mm"], 0.0),
        photos=photos,
        footer=footer,
        cover=cover,
    )


def _parse_cover(c: dict) -> CoverConfig:
    """Construit un :class:`CoverConfig` depuis la section ``[cover]``."""
    # Zone photos de la couverture : un simple rectangle (pas de forme en L).
    cp = c["photos"]
    photos = PhotoRegionConfig(
        top_mm=cp["top_mm"],
        bottom_mm=cp["bottom_mm"],
        left_mm=cp["left_mm"],
        right_mm=cp["right_mm"],
        text_right_mm=cp["left_mm"],  # pas de colonne de texte → rectangle plein
        text_bottom_mm=cp["top_mm"],
        gutter_mm=cp["gutter_mm"],
        max_crop_ratio=cp["max_crop_ratio"],
        corner_radius_mm=cp.get("corner_radius_mm", 0.0),
    )
    return CoverConfig(
        ecole=Rect(c["ecole_x_mm"], c["ecole_y_mm"], c["ecole_w_mm"], 0.0),
        classe=Rect(c["classe_x_mm"], c["classe_y_mm"], 0.0, 0.0),
        periode_x_mm=c["periode_x_mm"],
        periode_y_mm=c["periode_y_mm"],
        title=Rect(c["title_x_mm"], c["title_y_mm"], c["title_w_mm"], 0.0),
        number_gap_mm=c.get("number_gap_mm", 4.0),
        subtitle=Rect(c["subtitle_x_mm"], c["subtitle_y_mm"], c["subtitle_w_mm"], 0.0),
        rules_x0_mm=c["rules_x0_mm"],
        rules_x1_mm=c["rules_x1_mm"],
        rule_ys_mm=tuple(c.get("rule_ys_mm", [])),
        band=Rect(c["band_x_mm"], c["band_y_mm"], c["band_w_mm"], c["band_h_mm"]),
        summary=Rect(c["summary_x_mm"], c["summary_y_mm"], c["summary_w_mm"], 0.0),
        round_cx_mm=c["round_cx_mm"],
        round_cy_mm=c["round_cy_mm"],
        round_r_mm=c["round_r_mm"],
        logo=Rect(c["logo_x_mm"], c["logo_y_mm"], c["logo_w_mm"], c["logo_h_mm"]),
        photos=photos,
    )


def load_theme_config(path: Path) -> ThemeConfig:
    """Charge ``theme.toml`` et renvoie un :class:`ThemeConfig`."""
    data = read_toml(path)
    fonts = data["fonts"]
    photo = data.get("photo", {})
    header = data.get("header", {})
    return ThemeConfig(
        title_family=fonts["title_family"],
        body_family=fonts["body_family"],
        display_family=fonts.get("display_family", fonts["title_family"]),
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
