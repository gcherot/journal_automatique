"""Orchestration du moteur de layout.

Enchaîne ``selector → solver → scoring`` sur tous les gabarits candidats, conserve
la meilleure composition et assemble le :class:`~journal.models.PageLayout` final
(texte + photos placées).
"""

from __future__ import annotations

from journal.config import Config
from journal.layout.template import Template
from journal.models import Activity, PageLayout, PhotoInfo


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
    ...


def _place_texts(activity: Activity, config: Config) -> list:
    """Construit les blocs de texte (titre, description) aux zones fixes."""
    ...
