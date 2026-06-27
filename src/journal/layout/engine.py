"""Orchestration du moteur de layout.

Assemble une page d'activité au style « maquette du journal » :
- l'en-tête (encadré domaine/compétences + classe + période) ;
- la colonne de texte (accroche en gras + description) ;
- la mosaïque justifiée des photos, dans la zone en « L ».

Et la page de couverture (:func:`build_cover_layout`) : masthead, bandeau de texte
à gauche, mosaïque de photos à droite.

Produit un :class:`~journal.models.PageLayout` (contrat de rendu).
"""

from __future__ import annotations

import dataclasses
import math

from journal.config import Config, PageConfig, ThemeConfig
from journal.imaging.crop import compute_crop
from journal.layout.justified import pack_justified
from journal.models import (
    Activity,
    Cover,
    CropBox,
    PageLayout,
    Panel,
    PhotoInfo,
    PlacedPhoto,
    Rect,
    TextBlock,
)

#: Interligne utilisé pour estimer la hauteur de la colonne de texte (≈ rendu).
_LEADING = 1.3
#: Marge (mm) ajoutée sous le texte avant que les photos passent en pleine largeur.
_TEXT_BOTTOM_MARGIN_MM = 6.0


def build_page_layout(
    activity: Activity,
    photos: list[PhotoInfo],
    config: Config,
) -> PageLayout:
    """Construit le :class:`~journal.models.PageLayout` d'une activité.

    Args:
        activity: Activité (en-tête, accroche, description, photos).
        photos: Photos analysées correspondantes.
        config: Configuration page + thème.

    Returns:
        Le :class:`~journal.models.PageLayout` prêt à rendre.
    """
    page = config.page
    texts, panels = _build_header(activity, page)
    texts += _build_intro(activity, page)

    # La colonne de texte « repousse » les photos à droite tant qu'elle dure :
    # on estime sa hauteur pour que la mosaïque passe en pleine largeur juste après.
    text_bottom = _estimate_text_bottom(activity, page, config.theme)
    region = dataclasses.replace(page.photos, text_bottom_mm=text_bottom)
    placed = pack_justified(photos, region)

    return PageLayout(
        width_mm=page.width_mm,
        height_mm=page.height_mm,
        texts=texts,
        photos=placed,
        panels=panels,
        template_id="justified",
    )


def _estimate_text_bottom(activity: Activity, page: PageConfig, theme: ThemeConfig) -> float:
    """Estime l'ordonnée (mm) de fin de la colonne de texte (accroche + description).

    Approximation indépendante du moteur de rendu : on évalue le nombre de lignes à
    partir d'une largeur de caractère moyenne (~0,52 × taille de police). La valeur
    est bornée entre une hauteur minimale et la limite configurée, et reste sûre
    grâce à une marge sous le texte.
    """
    col = page.intro
    y = col.y
    if activity.title:
        y += _estimate_block_height(activity.title, col.w, theme.size("lead"))
        y += 2.0  # petit écart accroche → description
    if activity.description:
        y += _estimate_block_height(activity.description, col.w, theme.size("body"))
    y += _TEXT_BOTTOM_MARGIN_MM

    lo = page.photos.top_mm + 20.0
    hi = page.photos.text_bottom_mm
    return max(lo, min(y, hi))


def _estimate_block_height(text: str, width_mm: float, size_pt: float) -> float:
    """Hauteur (mm) approximative d'un paragraphe une fois renvoyé à la ligne."""
    char_w_mm = size_pt * 0.52 / 2.834646  # pt → mm
    chars_per_line = max(1, int(width_mm / char_w_mm))
    line_mm = size_pt * _LEADING / 2.834646

    lines = 0.0
    for paragraph in text.splitlines():
        stripped = paragraph.strip()
        if not stripped:
            lines += 0.6  # ligne vide (espacement de paragraphe)
            continue
        lines += math.ceil(len(stripped) / chars_per_line)
    return lines * line_mm


def _build_header(activity: Activity, page: PageConfig) -> tuple[list[TextBlock], list[Panel]]:
    """Construit les blocs de l'en-tête et l'encadré de fond éventuel."""
    h = page.header
    texts: list[TextBlock] = []
    panels: list[Panel] = []

    if activity.domaine or activity.competences:
        panels.append(
            Panel(rect_mm=h.box, color="header_box", radius_mm=3.0, border=True)
        )
    if activity.domaine:
        texts.append(
            TextBlock(
                text=activity.domaine,
                rect_mm=Rect(h.domaine_x_mm, h.domaine_y_mm, h.domaine_w_mm, 0.0),
                role="domaine",
            )
        )
    if activity.competences:
        texts.append(
            TextBlock(
                text=activity.competences,
                rect_mm=Rect(
                    h.competences_x_mm, h.competences_y_mm, h.competences_w_mm, 0.0
                ),
                role="competences",
            )
        )
    if activity.classe:
        texts.append(
            TextBlock(
                text=activity.classe,
                rect_mm=Rect(h.classe_x_mm, h.classe_y_mm, h.classe_w_mm, 0.0),
                role="classe",
            )
        )
    if activity.periode:
        texts.append(
            TextBlock(
                text=activity.periode,
                rect_mm=Rect(h.periode_x_mm, h.periode_y_mm, 0.0, 0.0),
                role="periode",
                align="right",
            )
        )
    return texts, panels


def _build_intro(activity: Activity, page: PageConfig) -> list[TextBlock]:
    """Construit l'accroche (gras) et la description, dans la colonne de gauche.

    Les deux blocs partagent la même colonne ; le moteur de rendu les empile
    (l'accroche puis la description), la hauteur exacte étant mesurée au rendu.
    """
    col = page.intro
    blocks: list[TextBlock] = []
    if activity.title:
        blocks.append(
            TextBlock(text=activity.title, rect_mm=Rect(col.x, col.y, col.w, 0.0), role="title")
        )
    if activity.description:
        blocks.append(
            TextBlock(
                text=activity.description,
                rect_mm=Rect(col.x, col.y, col.w, 0.0),
                role="description",
            )
        )
    return blocks


def build_cover_layout(
    cover: Cover,
    photos: list[PhotoInfo],
    config: Config,
    round_info: PhotoInfo | None = None,
) -> PageLayout:
    """Construit le :class:`~journal.models.PageLayout` de la page de couverture.

    Masthead en haut (école / classe / période, titre + numéro, sous-titre, séparés
    par des filets), logo éventuel, bandeau de texte à gauche (avec avatar rond
    éventuel), mosaïque de photos à droite. La couverture n'est pas numérotée.

    Args:
        round_info: Analyse de l'avatar du bandeau (pour centrer le recadrage sur le
            visage), si une photo ronde est fournie.
    """
    page = config.page
    c = page.cover

    panels: list[Panel] = [Panel(rect_mm=c.band, color="cover_band")]
    panels += [
        Panel(rect_mm=Rect(c.rules_x0_mm, y, c.rules_x1_mm - c.rules_x0_mm, 0.4), color="rule")
        for y in c.rule_ys_mm
    ]

    texts: list[TextBlock] = []
    if cover.ecole:
        texts.append(
            TextBlock(cover.ecole, Rect(c.ecole.x, c.ecole.y, c.ecole.w, 0.0), "cover_masthead")
        )
    if cover.classe:
        texts.append(
            TextBlock(
                cover.classe, Rect(c.classe.x, c.classe.y, 0.0, 0.0), "cover_masthead", "center"
            )
        )
    if cover.periode:
        texts.append(
            TextBlock(
                cover.periode, Rect(c.periode_x_mm, c.periode_y_mm, 0.0, 0.0),
                "cover_masthead", "right",
            )
        )
    if cover.title:
        texts.append(
            TextBlock(cover.title, Rect(c.title.x, c.title.y, c.title.w, 0.0), "cover_title")
        )
    if cover.number:
        # Numéro placé juste après le titre (position calculée au rendu).
        texts.append(
            TextBlock(cover.number, Rect(c.title.x, c.title.y, 0.0, 0.0), "cover_number")
        )
    if cover.subtitle:
        texts.append(
            TextBlock(
                cover.subtitle, Rect(c.subtitle.x, c.subtitle.y, c.subtitle.w, 0.0),
                "cover_subtitle", "center",
            )
        )
    if cover.summary:
        # Sans avatar, le sommaire démarre en haut du bandeau ; avec, sous l'avatar.
        summary_y = c.summary.y if cover.round_photo else c.band.y + 8.0
        texts.append(
            TextBlock(
                cover.summary, Rect(c.summary.x, summary_y, c.summary.w, 0.0), "cover_summary"
            )
        )

    placed = pack_justified(photos, c.photos)

    # Logo de l'école (contenu, non rogné) en haut à gauche.
    if cover.logo:
        placed.append(PlacedPhoto(path=cover.logo, rect_mm=c.logo, contain=True))

    # Avatar rond du bandeau (rogné en carré, centré sur le visage).
    if cover.round_photo:
        rect = Rect(c.round_cx_mm - c.round_r_mm, c.round_cy_mm - c.round_r_mm,
                    2 * c.round_r_mm, 2 * c.round_r_mm)
        crop = (
            compute_crop(round_info, 1.0, 1.0) if round_info is not None else CropBox()
        )
        placed.append(PlacedPhoto(path=cover.round_photo, rect_mm=rect, crop=crop, circle=True))

    return PageLayout(
        width_mm=page.width_mm,
        height_mm=page.height_mm,
        texts=texts,
        photos=placed,
        panels=panels,
        numbered=False,
        template_id="cover",
    )
