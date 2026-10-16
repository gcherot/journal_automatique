"""Mosaïque « justifiée » des photos (style album / maquette manuelle).

Principe : on remplit des **rectangles** avec des **rangées** de photos. Dans une
rangée, les photos ont la même hauteur et des largeurs proportionnelles à leur
ratio, et la rangée occupe exactement la largeur du rectangle — d'où des
alignements bord à bord, sans trous. Pour remplir aussi la **hauteur**, on choisit
le nombre de rangées qui minimise l'ajustement, puis on étire les hauteurs.

Les photos ne sont **jamais déformées** : chaque case a exactement le ratio de
la photo recadrée. L'étirement des hauteurs est absorbé par un léger recadrage,
borné par ``max_crop_ratio`` (15 %) ; au-delà, on laisse un peu de blanc en bas,
ou l'on réduit la mosaïque entière (centrée) si elle est trop haute.

La zone photos est en « L » : on la découpe en deux rectangles — à droite de la
colonne de texte (haut), puis pleine largeur (bas). Toutes les répartitions
« k photos en haut, le reste en bas » sont essayées ; on garde la meilleure
(peu de rognage, peu de blanc, tailles homogènes). Aucune photo n'est jamais
écartée : si c'est impossible, une erreur explicite est levée.
"""

from __future__ import annotations

import math

from journal.config import PhotoRegionConfig
from journal.imaging.crop import compute_crop
from journal.models import PhotoInfo, PlacedPhoto, Rect

#: Hauteur minimale (mm) du rectangle haut-droit pour qu'il accueille des photos.
#: En deçà (texte court), on passe directement en pleine largeur — cela évite des
#: photos étriquées ou trop recadrées dans une bande trop basse à droite du texte.
_MIN_TOP_BLOCK_H = 45.0
#: Poids du blanc résiduel face au rognage dans le choix de la mosaïque
#: (1.5 → laisser 10 % de blanc « coûte » autant que rogner les photos de 15 %).
_BLANK_WEIGHT = 1.5
#: Poids de l'écart de taille moyenne des photos entre le haut et le bas de page.
_HARMONY_WEIGHT = 0.15


def pack_justified(photos: list[PhotoInfo], region: PhotoRegionConfig) -> list[PlacedPhoto]:
    """Place les photos en mosaïque justifiée dans la zone en « L ».

    Args:
        photos: Photos analysées (ratios connus). L'ordre est réutilisé tel quel.
        region: Géométrie de la zone photos.

    Returns:
        La liste des :class:`~journal.models.PlacedPhoto` (rectangles en mm).
    """
    if not photos:
        return []

    gutter = region.gutter_mm
    # Bas de la colonne de texte, ramené dans la zone photos (garde-fou).
    text_bottom = min(max(region.text_bottom_mm, region.top_mm), region.bottom_mm)
    max_crop = region.max_crop_ratio

    # Le rectangle haut s'arrête une gouttière AVANT le rectangle bas, pour
    # garantir un espace vertical entre la dernière rangée du haut et la première
    # rangée pleine largeur (sinon elles se touchent à la frontière text_bottom).
    block_top = Rect(
        region.text_right_mm,
        region.top_mm,
        region.right_mm - region.text_right_mm,
        max(0.0, text_bottom - region.top_mm - gutter),
    )
    block_bottom = Rect(
        region.left_mm,
        text_bottom,
        region.right_mm - region.left_mm,
        max(0.0, region.bottom_mm - text_bottom),
    )

    n = len(photos)
    # On essaie toutes les répartitions « k photos en haut, le reste en bas » et on
    # garde la plus harmonieuse (peu de rognage, peu de blanc, tailles homogènes).
    top_usable = block_top.h >= _MIN_TOP_BLOCK_H and block_top.w > 0
    bottom_usable = block_bottom.h > 0 and block_bottom.w > 0
    candidates = [
        k for k in range(n + 1)
        if (k == 0 or top_usable) and (k == n or bottom_usable)
    ]
    best: tuple[float, list[PlacedPhoto]] | None = None
    for k_top in candidates:
        cost_top, top = _fill_rect(photos[:k_top], block_top, gutter, max_crop)
        cost_bot, bottom = _fill_rect(photos[k_top:], block_bottom, gutter, max_crop)
        if len(top) + len(bottom) != n:
            continue  # une photo ne tient pas : répartition impossible
        cost = _total_cost(block_top, cost_top, top, block_bottom, cost_bot, bottom)
        if best is None or cost < best[0]:
            best = (cost, top + bottom)

    if best is None:
        # Contrainte absolue : on n'oublie jamais une photo (ni un enfant !).
        raise ValueError(
            f"Impossible de placer les {n} photos : la zone photos est trop petite "
            "(description trop longue ?)."
        )
    return best[1]


def _total_cost(
    block_top: Rect,
    cost_top: float,
    top: list[PlacedPhoto],
    block_bottom: Rect,
    cost_bot: float,
    bottom: list[PlacedPhoto],
) -> float:
    """Coût d'une répartition haut/bas : qualité de chaque bloc + homogénéité.

    Un bloc vide compte comme entièrement blanc. On pénalise aussi l'écart de
    taille moyenne des photos entre les deux blocs (sinon de grandes photos en haut
    et des vignettes en bas, ou l'inverse).
    """
    area_top, area_bot = block_top.area(), block_bottom.area()
    total = area_top + area_bot
    if not top:
        cost_top = _BLANK_WEIGHT if area_top > 0 and block_top.h >= _MIN_TOP_BLOCK_H else 0.0
    if not bottom:
        cost_bot = _BLANK_WEIGHT if area_bot > 0 else 0.0
    cost = (cost_top * area_top + cost_bot * area_bot) / total if total > 0 else 0.0
    if top and bottom:
        mean_top = sum(p.rect_mm.area() for p in top) / len(top)
        mean_bot = sum(p.rect_mm.area() for p in bottom) / len(bottom)
        cost += _HARMONY_WEIGHT * abs(math.log(mean_top / mean_bot))
    return cost


def _fill_rect(
    photos: list[PhotoInfo], rect: Rect, gutter: float, max_crop: float
) -> tuple[float, list[PlacedPhoto]]:
    """Remplit ``rect`` avec une mosaïque justifiée, **sans jamais déformer**.

    Pour chaque nombre de rangées possible, on calcule la mosaïque « naturelle »
    (rangées pleine largeur, photos à leurs proportions) puis le facteur ``s`` qui
    étire ou tasse les hauteurs pour remplir le rectangle :

    - ``s > 1`` : les cases deviennent plus hautes → on rogne un peu la largeur des
      photos (part rognée = ``1 - 1/s``) ;
    - ``s < 1`` : les cases deviennent plus basses → on rogne un peu la hauteur
      (part rognée = ``1 - s``).

    ``s`` est borné pour que ce rognage reste ≤ ``max_crop``. Si cela ne suffit pas :
    - contenu trop court → un peu de blanc reste en bas ;
    - contenu trop haut → toute la mosaïque est **réduite** (largeur et hauteur
      ensemble, donc sans déformation) et centrée horizontalement.

    Ainsi le ratio de chaque case est toujours égal au ratio de la photo recadrée :
    l'image remplit sa case exactement, au PDF comme au PowerPoint.

    Returns:
        ``(coût, photos placées)``. Le coût (sans unité, plus petit = mieux) sert à
        comparer les répartitions ; une liste vide signifie « impossible ».
    """
    if not photos:
        return 0.0, []
    if rect.w <= 0 or rect.h <= 0:
        return float("inf"), []

    n = len(photos)
    s_min = 1.0 - max_crop          # tassement maximal (rognage de la hauteur)
    s_max = 1.0 / (1.0 - max_crop)  # étirement maximal (rognage de la largeur)

    best = None  # (coût, rangées, hauteurs naturelles, s, réduction globale)
    for rows_count in range(1, n + 1):
        rows = _partition(photos, rows_count)
        natural = [_row_height(row, rect.w, gutter) for row in rows]
        sum_natural = sum(natural)
        avail_h = rect.h - (rows_count - 1) * gutter
        if avail_h <= 0 or sum_natural <= 0:
            continue
        # On essaie plusieurs étirements : remplir exactement (si possible) n'est
        # pas toujours le meilleur compromis entre rognage et blanc.
        s_fill = min(max(avail_h / sum_natural, s_min), s_max)
        for s in {s_fill, 1.0, *(s_min + (s_max - s_min) * i / 10 for i in range(11))}:
            # Réduction globale (≤ 1) si la mosaïque reste trop haute.
            shrink = min(1.0, avail_h / (sum_natural * s))
            crop_part = 1.0 - min(s, 1.0 / s)  # part rognée de chaque photo
            used = (sum_natural * s * shrink) * (rect.w * shrink)
            blank = 1.0 - used / (avail_h * rect.w)  # part de blanc résiduel
            cost = crop_part + _BLANK_WEIGHT * blank
            if best is None or cost < best[0]:
                best = (cost, rows, natural, s, shrink)

    if best is None:  # rectangle trop petit pour la moindre rangée
        return float("inf"), []
    cost, rows, natural, s, shrink = best

    placed: list[PlacedPhoto] = []
    y = rect.y
    for row, h_natural in zip(rows, natural):
        h = h_natural * s * shrink
        row_w = sum(p.ratio * h_natural * shrink for p in row) + (len(row) - 1) * gutter
        x = rect.x + (rect.w - row_w) / 2.0
        for photo in row:
            w = photo.ratio * h_natural * shrink
            # Recadrage EXACT au ratio de la case (≤ max_crop par construction).
            crop = compute_crop(photo, w / h, max_crop)
            placed.append(PlacedPhoto(path=photo.path, rect_mm=Rect(x, y, w, h), crop=crop))
            x += w + gutter
        y += h + gutter
    return cost, placed


def _row_height(row: list[PhotoInfo], width: float, gutter: float) -> float:
    """Hauteur d'une rangée remplissant ``width`` à proportions naturelles."""
    sum_ratios = sum(p.ratio for p in row)
    if sum_ratios <= 0:
        return width
    return (width - (len(row) - 1) * gutter) / sum_ratios


def _partition(photos: list[PhotoInfo], rows_count: int) -> list[list[PhotoInfo]]:
    """Découpe contiguë en ``rows_count`` rangées équilibrées (hauteurs proches).

    Minimise la plus grande somme de ratios par rangée (partition linéaire, DP) :
    des rangées de « demande de largeur » comparables ont des hauteurs comparables.
    """
    n = len(photos)
    rows_count = min(rows_count, n)
    weights = [p.ratio for p in photos]

    prefix = [0.0] * (n + 1)
    for i in range(n):
        prefix[i + 1] = prefix[i] + weights[i]

    inf = float("inf")
    dp = [[inf] * (rows_count + 1) for _ in range(n + 1)]
    cut = [[0] * (rows_count + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(1, n + 1):
        for k in range(1, rows_count + 1):
            for j in range(k - 1, i):
                value = max(dp[j][k - 1], prefix[i] - prefix[j])
                if value < dp[i][k]:
                    dp[i][k] = value
                    cut[i][k] = j

    rows: list[list[PhotoInfo]] = []
    i, k = n, rows_count
    while k > 0:
        j = cut[i][k]
        rows.append(photos[j:i])
        i, k = j, k - 1
    rows.reverse()
    return rows
