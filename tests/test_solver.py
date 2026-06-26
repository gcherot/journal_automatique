"""Tests du solver de mise en page (`journal.layout.solver`)."""

from __future__ import annotations

import pytest


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_solve_places_all_photos() -> None:
    """Toutes les photos d'une activité reçoivent un rectangle."""
    ...


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_solve_stays_inside_photo_zone() -> None:
    """Aucun rectangle ne déborde de la zone photos."""
    ...


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_solve_crop_within_limit() -> None:
    """Les recadrages calculés respectent le seuil de 15 %."""
    ...
