"""Tests de la mosaïque justifiée (`journal.layout.justified`)."""

from __future__ import annotations

from journal.layout.justified import pack_justified, pack_uniform, place_photos

from tests.conftest import make_photos


def test_places_all_photos(photo_region) -> None:
    """Toutes les photos reçoivent un rectangle."""
    photos = make_photos([(1600, 900), (900, 1600), (1200, 1200)] * 3)  # 9
    placed = pack_justified(photos, photo_region)
    assert len(placed) == len(photos)
    assert {p.path for p in placed} == {p.path for p in photos}


def test_stays_inside_region(photo_region) -> None:
    """Aucun rectangle ne déborde de la zone photos."""
    photos = make_photos([(1600, 900)] * 18)
    placed = pack_justified(photos, photo_region)
    r = photo_region
    for p in placed:
        assert p.rect_mm.x >= r.left_mm - 1e-6
        assert p.rect_mm.y >= r.top_mm - 1e-6
        assert p.rect_mm.x + p.rect_mm.w <= r.right_mm + 1e-6
        assert p.rect_mm.y + p.rect_mm.h <= r.bottom_mm + 1e-6


def test_crop_within_limit(photo_region) -> None:
    """Les recadrages respectent le budget de 15 %."""
    photos = make_photos([(1600, 900), (900, 1600), (1200, 1200)] * 4)  # 12
    placed = pack_justified(photos, photo_region)
    for p in placed:
        assert p.crop.removed_ratio() <= photo_region.max_crop_ratio + 1e-9


def test_rows_fill_width(photo_region) -> None:
    """Les photos d'une même rangée s'étendent bord à bord sur la largeur utile."""
    photos = make_photos([(1600, 900)] * 9)
    placed = pack_justified(photos, photo_region)
    # Regroupe par ordonnée (rangées) et vérifie qu'une rangée atteint le bord droit.
    rows: dict[int, list] = {}
    for p in placed:
        rows.setdefault(round(p.rect_mm.y), []).append(p)
    reached_right = any(
        abs(max(p.rect_mm.x + p.rect_mm.w for p in row) - photo_region.right_mm) < 0.5
        for row in rows.values()
    )
    assert reached_right


def test_empty_photos(photo_region) -> None:
    assert pack_justified([], photo_region) == []


def _overlap(a, b, tol: float = 0.3) -> bool:
    ix = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
    iy = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    return ix > tol and iy > tol


def test_uniform_same_format_within_tolerance(photo_region) -> None:
    """En mode uniforme, les photos de même format ont la même taille à 15 % près."""
    specs = [(1600, 900), (1500, 1000), (1800, 1000), (1200, 800), (1700, 950)] * 2
    photos = make_photos(specs)  # toutes paysage, ratios variés
    placed = pack_uniform(photos, photo_region, 0.15)
    heights = [p.rect_mm.h for p in placed]
    assert max(heights) / min(heights) <= 1.15 + 1e-6
    # Aucune photo n'est recadrée en mode uniforme (proportions conservées).
    assert all(p.crop.removed_ratio() < 1e-9 for p in placed)


def test_uniform_no_overlap_or_overflow(photo_region) -> None:
    import dataclasses

    shapes = [(1600, 900), (900, 1600), (1200, 1200), (1500, 1000)]
    for text_bottom in range(55, 200, 11):
        for n in range(5, 16):
            photos = make_photos([shapes[(i * 5) % len(shapes)] for i in range(n)])
            region = dataclasses.replace(photo_region, text_bottom_mm=float(text_bottom))
            placed = pack_uniform(photos, region, 0.15)
            for i, a in enumerate(placed):
                assert a.rect_mm.x + a.rect_mm.w <= region.right_mm + 0.3
                assert a.rect_mm.y + a.rect_mm.h <= region.bottom_mm + 0.3
                for b in placed[i + 1 :]:
                    assert not _overlap(a.rect_mm, b.rect_mm)


def test_place_photos_dispatch(photo_region) -> None:
    """place_photos route vers le mode uniforme ou libre selon le drapeau."""
    photos = make_photos([(1600, 900), (900, 1600), (1200, 1200)] * 3)
    uni = place_photos(photos, photo_region, uniform=True)
    libre = place_photos(photos, photo_region, uniform=False)
    assert len(uni) == len(libre) == len(photos)
    # Uniforme : hauteurs de même format resserrées ; libre : pas de garantie.
    h_uni = [p.rect_mm.h for p in uni]
    assert max(h_uni) / min(h_uni) <= 1.15 + 1e-6


def test_no_overlap_or_overflow_across_configs(photo_region) -> None:
    """Aucune photo ne se chevauche ni ne déborde, quelle que soit la hauteur de texte.

    Couvre le bug de la rangée sous la « description » : un texte court rendait la
    bande haut-droite très basse, et sa photo débordait sur la 1re rangée pleine
    largeur. On balaie toutes les longueurs de texte et des formes variées.
    """
    import dataclasses

    shapes = [(1600, 900), (900, 1600), (1200, 1200), (1500, 1000), (1800, 700)]
    for text_bottom in range(55, 210, 9):
        for n in range(5, 20):
            specs = [shapes[(i * 7 + n) % len(shapes)] for i in range(n)]
            photos = make_photos(specs)
            region = dataclasses.replace(photo_region, text_bottom_mm=float(text_bottom))
            placed = pack_justified(photos, region)
            for i, a in enumerate(placed):
                assert a.rect_mm.y + a.rect_mm.h <= region.bottom_mm + 0.3
                for b in placed[i + 1 :]:
                    assert not _overlap(a.rect_mm, b.rect_mm), (
                        f"chevauchement (text_bottom={text_bottom}, n={n})"
                    )
