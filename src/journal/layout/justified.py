"""Mosaïque « justifiée » des photos (style album / maquette manuelle).

Principe : on remplit des **rectangles** avec des **rangées** de photos. Dans une
rangée, les photos ont la même hauteur et des largeurs proportionnelles à leur
ratio, et la rangée occupe exactement la largeur du rectangle — d'où des
alignements bord à bord, sans trous. Pour remplir aussi la **hauteur**, on choisit
le nombre de rangées qui minimise l'ajustement, puis on étire les hauteurs.

L'étirement est **borné par le budget de recadrage** (≤ ``max_crop_ratio``) : le
petit écart de proportions est absorbé par un recadrage « cover » centré sur la
zone importante. Si une zone ne peut être remplie sans dépasser ce budget, on
laisse simplement un peu de blanc (comme une maquette manuelle) plutôt que de
déformer ou d'étirer exagérément les photos.

La zone photos est en « L » : on la découpe en deux rectangles — à droite de la
colonne de texte (haut), puis pleine largeur (bas). Le nombre de photos affecté à
chaque rectangle est proportionnel à sa surface, pour des tailles homogènes.
"""

from __future__ import annotations

from journal.config import PhotoRegionConfig
from journal.imaging.crop import compute_crop
from journal.models import PhotoInfo, PlacedPhoto, Rect

#: Hauteur minimale (mm) du rectangle haut-droit pour qu'il accueille des photos.
#: En deçà (texte court), on passe directement en pleine largeur — cela évite des
#: photos étriquées ou trop recadrées dans une bande trop basse à droite du texte.
_MIN_TOP_BLOCK_H = 45.0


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
    max_crop = region.max_crop_ratio

    # Le rectangle haut s'arrête une gouttière AVANT le rectangle bas, pour
    # garantir un espace vertical entre la dernière rangée du haut et la première
    # rangée pleine largeur (sinon elles se touchent à la frontière text_bottom).
    block_top = Rect(
        region.text_right_mm,
        region.top_mm,
        region.right_mm - region.text_right_mm,
        max(0.0, region.text_bottom_mm - region.top_mm - gutter),
    )
    block_bottom = Rect(
        region.left_mm,
        region.text_bottom_mm,
        region.right_mm - region.left_mm,
        max(0.0, region.bottom_mm - region.text_bottom_mm),
    )

    n = len(photos)
    if block_top.h < _MIN_TOP_BLOCK_H:
        k_top = 0  # bande trop courte (texte bref) : tout en pleine largeur
    else:
        k_top = _split_count(n, block_top.area(), block_bottom.area())

    placed: list[PlacedPhoto] = []
    if k_top > 0:
        placed += _fill_rect(photos[:k_top], block_top, gutter, max_crop)
    placed += _fill_rect(photos[k_top:], block_bottom, gutter, max_crop)
    return placed


def _split_count(n: int, area_top: float, area_bottom: float) -> int:
    """Nombre de photos affectées au rectangle haut (proportionnel aux surfaces)."""
    if area_top <= 0:
        return 0
    if area_bottom <= 0:
        return n
    if n < 2:
        return 0
    k = round(n * area_top / (area_top + area_bottom))
    return max(1, min(k, n - 1))


def _fill_rect(
    photos: list[PhotoInfo], rect: Rect, gutter: float, max_crop: float
) -> list[PlacedPhoto]:
    """Remplit ``rect`` avec une mosaïque justifiée (étirement borné par le crop)."""
    if not photos or rect.w <= 0 or rect.h <= 0:
        return []

    n = len(photos)
    # Étirement maximal vers le haut (le bas n'est PAS borné, pour ne jamais
    # déborder du rectangle : un contenu trop haut est réduit pile à la hauteur,
    # le recadrage par photo restant plafonné à ``max_crop`` au moment du rendu).
    scale_max = 1.0 / (1.0 - max_crop)

    best: tuple[float, list[list[PhotoInfo]], list[float], float] | None = None
    for rows_count in range(1, n + 1):
        rows = _partition(photos, rows_count)
        natural = [_row_height(row, rect.w, gutter) for row in rows]
        sum_natural = sum(natural)
        avail_h = rect.h - (rows_count - 1) * gutter
        if avail_h <= 0 or sum_natural <= 0:
            continue
        # Échelle qui remplit exactement la hauteur, plafonnée en étirement haut
        # mais jamais en réduction → la mosaïque ne dépasse jamais le rectangle.
        scale = min(avail_h / sum_natural, scale_max)
        placed_h = sum_natural * scale
        crop_cost = 1.0 - min(scale, 1.0 / scale)  # retouche de proportion
        leftover = max(0.0, avail_h - placed_h) / rect.h  # blanc résiduel
        cost = crop_cost + 0.5 * leftover
        if best is None or cost < best[0]:
            best = (cost, rows, natural, scale)

    if best is None:  # garde-fou
        best = (0.0, [photos], [rect.h], 1.0)
    _cost, rows, natural, scale = best

    placed: list[PlacedPhoto] = []
    y = rect.y
    for row, h_natural in zip(rows, natural):
        h = h_natural * scale
        x = rect.x
        for photo in row:
            w = photo.ratio * h_natural  # largeurs : remplissent exactement rect.w
            target_ratio = w / h if h else photo.ratio
            crop = compute_crop(photo, target_ratio, max_crop)
            placed.append(PlacedPhoto(path=photo.path, rect_mm=Rect(x, y, w, h), crop=crop))
            x += w + gutter
        y += h + gutter
    return placed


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
