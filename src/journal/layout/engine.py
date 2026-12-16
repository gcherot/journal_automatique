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
#: Écart minimal (mm) entre deux textes d'en-tête voisins (classe ↔ période…).
_HEADER_GAP_MM = 6.0
#: Taille minimale (pt) d'un texte d'en-tête réduit pour tenir à sa place ;
#: en dessous, il passe plutôt sur deux lignes.
_HEADER_MIN_PT = 10.5
#: Taille minimale (pt) des textes du haut de la couverture.
_COVER_MIN_PT = 8.0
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
    # Classe et période partagent la même ligne : la période (alignée à droite)
    # est placée d'abord, la classe prend la place restante. Trop longue, la classe
    # est réduite un peu, puis passe sur deux lignes : jamais de chevauchement.
    periode_left = h.periode_x_mm
    if activity.periode:
        size, width = _fit_size(activity.periode, "periode", theme, h.classe_w_mm / 2)
        periode_left = h.periode_x_mm - width
        texts.append(
            TextBlock(
                text=activity.periode,
                rect_mm=Rect(h.periode_x_mm, _same_baseline(h.periode_y_mm, "periode", size,
                                                            theme, activity.periode, width),
                             width, 0.0),
                role="periode",
                align="right",
                size_pt=size,
            )
        )
    if activity.classe:
        gap = _HEADER_GAP_MM if activity.periode else 0.0
        room = min(h.classe_w_mm, periode_left - gap - h.classe_x_mm)
        size, _width = _fit_size(activity.classe, "classe", theme, room)
        texts.append(
            TextBlock(
                text=activity.classe,
                rect_mm=Rect(h.classe_x_mm, _same_baseline(h.classe_y_mm, "classe", size, theme,
                                                            activity.classe, room),
                             room, 0.0),
                role="classe",
                size_pt=size,
            )
        )
    return texts, panels


def _same_baseline(
    y_mm: float, role: str, size: float | None, theme: ThemeConfig,
    text: str = "", width_mm: float = 0.0,
) -> float:
    """Décale un texte réduit vers le bas pour garder la ligne de base des voisins.

    Pas de décalage si le texte passe sur plusieurs lignes (il doit alors
    commencer au plus haut pour ne pas déborder vers le bas).
    """
    if size is None:
        return y_mm
    if text and textfit.text_width_mm(text, _role_font(role), size) > width_mm + 1e-6:
        return y_mm
    return y_mm + (theme.size(role) - size) / textfit.MM


def _fit_size(
    text: str, role: str, theme: ThemeConfig, max_width_mm: float,
    min_pt: float = _HEADER_MIN_PT,
) -> tuple[float | None, float]:
    """Taille de police permettant à ``text`` de tenir dans ``max_width_mm``.

    Returns:
        ``(taille, largeur)`` : ``taille`` vaut ``None`` si celle du thème convient
        (rien à changer), sinon la taille réduite, au plus jusqu'à ``min_pt``
        (au-delà, le texte passera sur deux lignes) ;
        ``largeur`` est la largeur du texte à cette taille, plafonnée à
        ``max_width_mm``.
    """
    font = _role_font(role)
    size = theme.size(role)
    width = textfit.text_width_mm(text, font, size)
    if width <= max_width_mm:
        return None, width
    while size > min_pt and textfit.text_width_mm(text, font, size) > max_width_mm:
        size -= 0.5
    return size, min(textfit.text_width_mm(text, font, size), max_width_mm)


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


def _cover_masthead(cover: Cover, c, theme: ThemeConfig) -> list[TextBlock]:
    """Ligne « école (gauche) · classe (centre) · période (droite) » sans chevauchement.

    Si les trois textes tiennent à leur taille normale, rien ne change. Sinon,
    chacun reçoit un tiers de la largeur ; un texte trop long pour son tiers est
    réduit, puis passe sur deux lignes.
    """
    role = "cover_masthead"
    font = _role_font(role)
    size = theme.size(role)
    center, left, right = c.classe.x, c.ecole.x, c.periode_x_mm
    widths = {
        "ecole": textfit.text_width_mm(cover.ecole, font, size) if cover.ecole else 0.0,
        "classe": textfit.text_width_mm(cover.classe, font, size) if cover.classe else 0.0,
        "periode": textfit.text_width_mm(cover.periode, font, size) if cover.periode else 0.0,
    }
    fits = (
        left + widths["ecole"] + _HEADER_GAP_MM <= center - widths["classe"] / 2
        and center + widths["classe"] / 2 + _HEADER_GAP_MM <= right - widths["periode"]
        and widths["ecole"] <= c.ecole.w
    )
    third = (right - left - 2 * _HEADER_GAP_MM) / 3

    def block(text: str, x: float, y: float, align: str, natural: float) -> TextBlock:
        if fits:
            return TextBlock(text, Rect(x, y, natural if align != "left" else c.ecole.w, 0.0),
                             role, align)
        # Couverture : on réduit davantage plutôt que de passer sur deux lignes,
        # car les filets du bandeau sont juste en dessous.
        fsize, fwidth = _fit_size(text, role, theme, third, min_pt=_COVER_MIN_PT)
        return TextBlock(text, Rect(x, _same_baseline(y, role, fsize, theme, text, third),
                                    third if align != "right" else fwidth, 0.0),
                         role, align, fsize)

    blocks: list[TextBlock] = []
    if cover.ecole:
        blocks.append(block(cover.ecole, left, c.ecole.y, "left", widths["ecole"]))
    if cover.classe:
        blocks.append(block(cover.classe, center, c.classe.y, "center", widths["classe"]))
    if cover.periode:
        blocks.append(block(cover.periode, right, c.periode_y_mm, "right", widths["periode"]))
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
    texts += _cover_masthead(cover, c, config.theme)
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
