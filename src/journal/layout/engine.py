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
from journal.loader import warn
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
#: en dessous, il passe plutôt à la ligne (autant de lignes que nécessaire).
_HEADER_MIN_PT = 10.5
#: Taille minimale (pt) des textes du haut de la couverture sur une seule ligne.
_COVER_MIN_PT = 8.0
#: Plancher (pt) des textes du haut de la couverture passés sur deux lignes.
_COVER_FLOOR_PT = 7.0
#: Nombre maximal de lignes d'un texte du haut de la couverture (place sous les
#: filets) ; au-delà, même au plancher, le texte est raccourci avec « … ».
_COVER_MAX_LINES = 2
#: Remontée (mm) des textes du haut de la couverture quand ils passent sur deux lignes.
_COVER_WRAP_RAISE_MM = 2.0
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
    texts += _classe_periode(activity, h, theme)
    return texts, panels


def _classe_periode(activity: Activity, h, theme: ThemeConfig) -> list[TextBlock]:
    """Classe (à gauche) et période (alignée à droite) sur une même ligne, sans chevauchement.

    Si les deux textes tiennent côte à côte à leur taille normale, rien ne change.
    Sinon, ils sont d'abord réduits ensemble (même taille, jusqu'à ``_HEADER_MIN_PT``) ;
    si cela ne suffit pas, chacun reçoit une part de la largeur et passe à la ligne
    (deux lignes ou plus selon sa longueur : l'en-tête d'une page d'activité a de la
    place sous la classe et la période). Les premières lignes gardent la même ligne
    de base.
    """
    classe, periode = activity.classe, activity.periode
    if not classe and not periode:
        return []
    left, right = h.classe_x_mm, h.periode_x_mm
    available = right - left - (_HEADER_GAP_MM if classe and periode else 0.0)

    def sizes(cut: float) -> tuple[float, float]:
        return theme.size("classe") - cut, theme.size("periode") - cut

    def widths(cut: float) -> tuple[float, float]:
        sc, sp = sizes(cut)
        # (+ un soupçon de marge : le rendu ne doit pas couper une ligne qui tient pile)
        wc = textfit.text_width_mm(classe, _role_font("classe"), sc) + 0.05 if classe else 0.0
        wp = textfit.text_width_mm(periode, _role_font("periode"), sp) + 0.05 if periode else 0.0
        return wc, wp

    # Réduction commune (par demi-points) : les deux textes restent assortis.
    cut = 0.0
    wc, wp = widths(cut)
    while wc + wp > available and min(sizes(cut + 0.5)) >= _HEADER_MIN_PT:
        cut += 0.5
        wc, wp = widths(cut)
    if wc + wp > available:
        # Même réduits, ils ne tiennent pas : le plus court garde sa largeur s'il
        # tient dans la moitié, l'autre prend le reste et passe à la ligne (autant
        # de lignes que nécessaire).
        half = available / 2
        if wc <= half:
            wp = available - wc
        elif wp <= half:
            wc = available - wp
        else:
            wc = wp = half
    sc, sp = sizes(cut) if cut else (None, None)
    blocks = []
    if classe:
        y = _same_baseline(h.classe_y_mm, "classe", sc, theme)
        blocks.append(TextBlock(classe, Rect(left, y, wc, 0.0), "classe", size_pt=sc))
    if periode:
        y = _same_baseline(h.periode_y_mm, "periode", sp, theme)
        blocks.append(TextBlock(periode, Rect(right, y, wp, 0.0), "periode", "right", size_pt=sp))
    return blocks


def _same_baseline(y_mm: float, role: str, size: float | None, theme: ThemeConfig) -> float:
    """Décale un texte réduit vers le bas pour garder la ligne de base prévue."""
    if size is None:
        return y_mm
    return y_mm + (theme.size(role) - size) / textfit.MM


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

    Les filets du bandeau sont juste en dessous : aucun texte ne doit les toucher.

    1. Si les trois textes tiennent sur une ligne à leur taille normale, rien ne
       change ; sinon ils sont réduits ensemble, jusqu'à ``_COVER_MIN_PT``.
    2. S'ils ne tiennent toujours pas, ils passent sur **deux lignes au plus**
       (remontés de ``_COVER_WRAP_RAISE_MM``) : un texte court garde sa largeur, un
       texte long reçoit toute la place laissée par les autres ; la taille descend
       si besoin jusqu'au plancher ``_COVER_FLOOR_PT``.
    3. Au-delà (texte de plus de 130 caractères environ, sans doute une erreur de
       saisie), le texte est raccourci proprement avec « … » à la fin de la
       deuxième ligne, et un avertissement le signale. Choix retenu plutôt qu'une
       taille encore plus petite : un texte illisible n'aide pas les parents.
    """
    role = "cover_masthead"
    font = _role_font(role)
    left, center, right = c.ecole.x, c.classe.x, c.periode_x_mm
    items = [(cover.ecole, left, c.ecole.y, "left"),
             (cover.classe, center, c.classe.y, "center"),
             (cover.periode, right, c.periode_y_mm, "right")]
    items = [it for it in items if it[0]]

    def natural(text: str, size: float) -> float:
        return textfit.text_width_mm(text, font, size) + 0.05

    def spans_of(widths: list[float]) -> list[tuple[float, float]]:
        """Bords gauche / droit (mm) de chaque texte, pour ces largeurs."""
        out = []
        for (_text, x, _y, align), w in zip(items, widths):
            out.append((x, x + w) if align == "left" else
                       (x - w / 2, x + w / 2) if align == "center" else (x - w, x))
        return out

    def fits(size: float) -> bool:
        spans = spans_of([natural(it[0], size) for it in items])
        ok = all(a[1] + _HEADER_GAP_MM <= b[0] for a, b in zip(spans, spans[1:]))
        return ok and all(a >= left - 1e-6 and b <= right + 1e-6 for a, b in spans)

    def allot(size: float) -> list[float]:
        """Largeurs sur plusieurs lignes : part égale, puis la place libre aux longs."""
        nat = [natural(it[0], size) for it in items]
        aligns = [it[3] for it in items]
        full = right - left
        # Part égale valable quelle que soit la place des autres : la moitié pour
        # école + période, sinon un tiers (la classe, centrée, déborde des deux côtés).
        share = (full - _HEADER_GAP_MM) / 2 if aligns == ["left", "right"] \
            else (full - 2 * _HEADER_GAP_MM) / 3
        widths = [min(n, share) for n in nat]
        for i in sorted(range(len(items)), key=lambda i: aligns[i] == "center"):
            if nat[i] <= widths[i]:
                continue  # texte court : il garde sa largeur
            w = dict(zip(aligns, widths))
            if aligns[i] == "left":
                edge = center - w["center"] / 2 if "center" in w \
                    else right - w.get("right", -_HEADER_GAP_MM)
                room = edge - _HEADER_GAP_MM - left
            elif aligns[i] == "right":
                edge = center + w["center"] / 2 if "center" in w \
                    else left + w.get("left", -_HEADER_GAP_MM)
                room = right - edge - _HEADER_GAP_MM
            else:
                room = 2 * min(center - left - w.get("left", -_HEADER_GAP_MM) - _HEADER_GAP_MM,
                               right - center - w.get("right", -_HEADER_GAP_MM)
                               - _HEADER_GAP_MM)
            widths[i] = max(widths[i], min(nat[i], room))
        return widths

    def lines(text: str, size: float, width: float) -> int:
        return len(textfit.wrap_text(text, font, size, width * textfit.MM))

    normal = theme.size(role)
    size = normal
    while not fits(size) and size - 0.5 >= _COVER_MIN_PT:
        size -= 0.5
    texts = [it[0] for it in items]
    if fits(size):
        spans = spans_of([natural(t, size) for t in texts])
        shift = 0.0 if size == normal else (normal - size) / textfit.MM
    else:
        # Deux lignes au plus, en réduisant jusqu'au plancher si besoin.
        size = _COVER_MIN_PT
        widths = allot(size)
        while (any(lines(t, size, w) > _COVER_MAX_LINES for t, w in zip(texts, widths))
               and size - 0.5 >= _COVER_FLOOR_PT):
            size -= 0.5
            widths = allot(size)
        for k, (text, w) in enumerate(zip(texts, widths)):
            if lines(text, size, w) > _COVER_MAX_LINES:
                texts[k] = _shorten(text, font, size, w, _COVER_MAX_LINES)
                quoi = {"left": "école", "center": "classe", "right": "période"}[items[k][3]]
                warn(f"Couverture : texte trop long pour le haut de la page, raccourci par "
                     f"« … » ({quoi} : « {_debut(text)} »). Raccourcissez ce texte.")
        spans = spans_of(widths)
        shift = -_COVER_WRAP_RAISE_MM
    reduced = None if size == normal else size
    blocks = []
    for text, (_t, x, y, align), (a, b) in zip(texts, items, spans):
        blocks.append(TextBlock(text, Rect(x, y + shift, b - a, 0.0), role, align, reduced))
    return blocks


def _shorten(text: str, font: str, size: float, width_mm: float, max_lines: int) -> str:
    """Raccourcit ``text`` (fin remplacée par « … ») pour tenir en ``max_lines`` lignes.

    Coupe entre deux mots si possible, sinon au caractère (mot très long).
    """
    def ok(candidate: str) -> bool:
        return len(textfit.wrap_text(candidate, font, size, width_mm * textfit.MM)) \
            <= max_lines

    words = text.split()
    for m in range(len(words) - 1, 0, -1):
        candidate = " ".join(words[:m]).rstrip(" ,;:-–") + "…"
        if ok(candidate):
            return candidate
    flat = " ".join(words)
    for k in range(len(flat) - 1, 0, -1):
        candidate = flat[:k].rstrip() + "…"
        if ok(candidate):
            return candidate
    return "…"


def _debut(text: str, max_words: int = 5) -> str:
    """Premiers mots d'un texte, pour un avertissement."""
    words = text.split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")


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
