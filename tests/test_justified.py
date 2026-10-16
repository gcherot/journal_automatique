"""Tests de la mosaïque justifiée (`journal.layout.justified`)."""

from __future__ import annotations

from journal.layout.justified import pack_justified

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


def _random_pages(photo_region, trials: int = 200):
    """Génère des pages aléatoires (photos tablette/téléphone, textes variés)."""
    import dataclasses
    import random

    rng = random.Random(7)
    formats = [(4032, 3024), (3024, 4032), (1920, 1080), (1080, 1920), (3000, 3000)]
    for _ in range(trials):
        photos = make_photos([rng.choice(formats) for _ in range(rng.randint(1, 16))])
        region = dataclasses.replace(photo_region, text_bottom_mm=rng.uniform(55, 200))
        yield photos, region, pack_justified(photos, region)


def test_never_distorts(photo_region) -> None:
    """Chaque case a exactement le ratio de sa photo recadrée (aucun étirement)."""
    for photos, _region, placed in _random_pages(photo_region):
        by_path = {p.path: p for p in photos}
        for cell in placed:
            photo = by_path[cell.path]
            shown = photo.ratio * cell.crop.w / cell.crop.h
            assert abs(cell.rect_mm.ratio / shown - 1.0) < 1e-6


def test_crop_budget_and_all_photos(photo_region) -> None:
    """Toutes les photos sont placées, une seule fois, avec un rognage ≤ 15 %."""
    for photos, region, placed in _random_pages(photo_region):
        assert sorted(p.path for p in placed) == sorted(p.path for p in photos)
        for cell in placed:
            assert cell.crop.removed_ratio() <= region.max_crop_ratio + 1e-9
