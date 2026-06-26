"""Tests de la sélection de gabarits (`journal.layout.selector`)."""

from __future__ import annotations

import pytest


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_select_returns_candidate_for_known_count() -> None:
    """Pour 9 photos, au moins un gabarit candidat est renvoyé."""
    ...


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_select_falls_back_for_unknown_count() -> None:
    """Pour un nombre sans gabarit dédié, une grille de secours est générée."""
    ...
