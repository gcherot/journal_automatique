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
    ...
