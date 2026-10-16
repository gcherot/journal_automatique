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

from journal import textfit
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

#: Marge (mm) ajoutée sous le texte avant que les photos passent en pleine largeur.
_TEXT_BOTTOM_MARGIN_MM = 4.0
#: Hauteur minimale (mm) laissée aux photos pleine largeur sous un texte long.
_MIN_PHOTO_BAND_MM = 60.0
#: Écart (mm) entre le domaine et les compétences dans l'encadré d'en-tête.
_DOMAINE_GAP_MM = 1.5
#: Marge (mm) sous le dernier texte de l'encadré d'en-tête (hauteur variable).
_HEADER_BOX_PADDING_MM = 4.0
#: Polices intégrées de repli (en l'absence de TTF body/title) — mesure du texte.
_FONT_BOLD = "Helvetica-Bold"
_FONT_BODY = "Helvetica"


def _role_font(role: str) -> str:
    """Police (intégrée) utilisée pour mesurer un rôle de texte d'activité."""
    return _FONT_BOLD if role in ("domaine", "title") else _FONT_BODY


def _text_height(text: str, role: str, size_pt: float, width_mm: float) -> float:
    """Hauteur (mm) d'un bloc de texte, mesurée comme au rendu."""
    return textfit.text_height_mm(text, _role_font(role), size_pt, width_mm)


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
    texts, panels = _build_header(activity, page, config.theme)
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
    """Ordonnée (mm) de fin de la colonne de texte (accroche + description).

    La hauteur est mesurée comme au rendu (mêmes polices et largeur), de sorte que
    l'espace sous le texte ne dépende que de la marge ``_TEXT_BOTTOM_MARGIN_MM``.
    """
    col = page.intro
    y = col.y
    if activity.title:
        y += _text_height(activity.title, "title", theme.size("lead"), col.w)
        y += 2.0  # petit écart accroche → description
    if activity.description:
        y += _text_height(activity.description, "description", theme.size("body"), col.w)
    y += _TEXT_BOTTOM_MARGIN_MM

    # Texte long : la colonne descend plus bas et les photos pleine largeur
    # commencent après elle (on ne laisse jamais le texte passer sous une photo).
    # Au-delà de la limite, il ne resterait plus assez de place pour les photos.
    limit = page.photos.bottom_mm - _MIN_PHOTO_BAND_MM
    if y > limit:
        raise ValueError(
            f"Le texte de l'activité « {activity.source_dir.name} » est trop long pour "
            "tenir sur la page avec les photos : raccourcissez la description."
        )
    lo = page.photos.top_mm + 20.0
    return max(lo, y)


def _build_header(
    activity: Activity, page: PageConfig, theme: ThemeConfig
) -> tuple[list[TextBlock], list[Panel]]:
    """Construit les blocs de l'en-tête et l'encadré de fond éventuel.

    L'encadré (domaine + compétences) a une **hauteur variable** : il épouse la
    hauteur réelle du texte des compétences au lieu d'une hauteur fixe.
    """
    h = page.header
    texts: list[TextBlock] = []
    panels: list[Panel] = []

    if activity.domaine or activity.competences:
        box = _fit_header_box(activity, page, theme)
        panels.append(Panel(rect_mm=box, color="header_box", radius_mm=3.0, border=True))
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
                    h.competences_x_mm,
                    _competences_y(activity, page, theme),
                    h.competences_w_mm,
                    0.0,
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


def _competences_y(activity: Activity, page: PageConfig, theme: ThemeConfig) -> float:
    """Ordonnée des compétences : position prévue, ou sous le domaine s'il est long."""
    h = page.header
    y = h.competences_y_mm
    if activity.domaine:
        domaine_bottom = h.domaine_y_mm + _text_height(
            activity.domaine, "domaine", theme.size("domaine"), h.domaine_w_mm
        )
        y = max(y, domaine_bottom + _DOMAINE_GAP_MM)
    return y


def _fit_header_box(activity: Activity, page: PageConfig, theme: ThemeConfig) -> Rect:
    """Encadré d'en-tête à hauteur variable, ajustée au texte des compétences."""
    h = page.header
    bottom = h.box.y
    if activity.domaine:
        bottom = max(
            bottom,
            h.domaine_y_mm
            + _text_height(activity.domaine, "domaine", theme.size("domaine"), h.domaine_w_mm),
        )
    if activity.competences:
        bottom = max(
            bottom,
            _competences_y(activity, page, theme)
            + _text_height(
                activity.competences, "competences", theme.size("competences"), h.competences_w_mm
            ),
        )
    bottom += _HEADER_BOX_PADDING_MM
    # Ne pas empiéter sur la colonne de texte qui démarre juste en dessous.
    bottom = min(bottom, page.intro.y - 2.0)
    return Rect(h.box.x, h.box.y, h.box.w, max(0.0, bottom - h.box.y))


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
