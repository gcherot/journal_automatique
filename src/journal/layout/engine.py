"""Orchestration du moteur de layout.

Enchaîne ``selector → solver → scoring`` sur tous les gabarits candidats, conserve
la meilleure composition et assemble le :class:`~journal.models.PageLayout` final
(texte + photos placées).
"""

from __future__ import annotations

from journal.config import Config
from journal.layout.scoring import score
from journal.layout.selector import select_templates
from journal.layout.solver import solve
from journal.layout.template import Template
from journal.models import Activity, PageLayout, PhotoInfo, TextBlock


def build_page_layout(
    activity: Activity,
    photos: list[PhotoInfo],
    config: Config,
    templates_by_count: dict[int, list[Template]],
) -> PageLayout:
    """Construit le meilleur :class:`~journal.models.PageLayout` pour une activité.

    Args:
        activity: Activité (titre, description, photos).
        photos: Photos analysées correspondantes.
        config: Configuration page + thème.
        templates_by_count: Gabarits disponibles indexés par nombre de photos.

    Returns:
        Le :class:`~journal.models.PageLayout` retenu (meilleur score).
    """
    candidates = select_templates(photos, templates_by_count)

    best = None
    best_score = float("-inf")
    for template in candidates:
        candidate = solve(template, photos, config.page)
        value = score(candidate, photos, config.page)
        if value > best_score:
            best_score = value
            best = candidate

    assert best is not None  # select_templates renvoie toujours au moins un gabarit

    return PageLayout(
        width_mm=config.page.width_mm,
        height_mm=config.page.height_mm,
        texts=_place_texts(activity, config),
        photos=best.placed,
        template_id=best.template_id,
        score=best_score,
    )


def _place_texts(activity: Activity, config: Config) -> list[TextBlock]:
    """Construit les blocs de texte (titre, description) aux zones fixes."""
    blocks = [
        TextBlock(text=activity.title, rect_mm=config.page.title_zone, role="title"),
    ]
    if activity.description:
        blocks.append(
            TextBlock(
                text=activity.description,
                rect_mm=config.page.description_zone,
                role="description",
            )
        )
    return blocks
