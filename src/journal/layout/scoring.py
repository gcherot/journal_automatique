"""Notation d'une composition candidate.

Évalue la qualité d'un :class:`~journal.layout.solver.CandidateLayout` selon les
objectifs du cahier des charges :
- usage optimal de l'espace disponible ;
- recadrages limités et respectant la zone importante ;
- alignements réguliers ;
- marges/gouttières homogènes ;
- tailles harmonieuses.

Plus la note est élevée, meilleure est la composition.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import pstdev

from journal.config import PageConfig
from journal.layout.solver import CandidateLayout
from journal.models import PhotoInfo


@dataclass(frozen=True)
class ScoreWeights:
    """Pondération des critères de notation."""

    space_usage: float = 1.0
    crop_penalty: float = 1.0
    alignment: float = 0.6
    margin_uniformity: float = 0.4
    size_harmony: float = 0.5


def score(
    candidate: CandidateLayout,
    photos: list[PhotoInfo],
    page: PageConfig,
    weights: ScoreWeights = ScoreWeights(),
) -> float:
    """Note une composition candidate (plus haut = meilleur)."""
    if not candidate.placed:
        return float("-inf")

    zone_area = page.photos_zone.area()

    # 1. Usage de l'espace : part de la zone photos couverte (gouttières comprises).
    covered = sum(p.rect_mm.area() for p in candidate.placed)
    space_usage = covered / zone_area if zone_area else 0.0

    # 2. Recadrage : surface moyenne retirée (à minimiser).
    avg_crop = sum(p.crop.removed_ratio() for p in candidate.placed) / len(candidate.placed)

    # 3. Alignement : régularité des bords x/y (faible dispersion = grille propre).
    xs = [round(p.rect_mm.x, 1) for p in candidate.placed]
    ys = [round(p.rect_mm.y, 1) for p in candidate.placed]
    alignment = 1.0 / (1.0 + pstdev(xs) + pstdev(ys)) if len(candidate.placed) > 1 else 1.0

    # 4. Homogénéité des marges : dispersion des hauteurs/largeurs de cellules.
    ws = [p.rect_mm.w for p in candidate.placed]
    hs = [p.rect_mm.h for p in candidate.placed]
    margin_uniformity = 1.0 / (1.0 + pstdev(ws) + pstdev(hs)) if len(candidate.placed) > 1 else 1.0

    # 5. Harmonie des tailles : dispersion des surfaces de photos.
    areas = [p.rect_mm.area() for p in candidate.placed]
    mean_area = sum(areas) / len(areas)
    size_harmony = 1.0 / (1.0 + (pstdev(areas) / mean_area)) if mean_area and len(areas) > 1 else 1.0

    return (
        weights.space_usage * space_usage
        - weights.crop_penalty * avg_crop
        + weights.alignment * alignment
        + weights.margin_uniformity * margin_uniformity
        + weights.size_harmony * size_harmony
    )
