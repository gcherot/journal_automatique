"""Tests de l'analyse et du recadrage des photos (`journal.imaging`)."""

from __future__ import annotations

import pytest

from journal.imaging.analyze import classify_orientation
from journal.models import Orientation


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_classify_orientation_landscape() -> None:
    assert classify_orientation(1600, 900) is Orientation.LANDSCAPE


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_classify_orientation_portrait() -> None:
    assert classify_orientation(900, 1600) is Orientation.PORTRAIT


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_classify_orientation_square() -> None:
    assert classify_orientation(1000, 1000) is Orientation.SQUARE


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_crop_respects_max_ratio() -> None:
    """Le recadrage ne doit jamais retirer plus que le seuil autorisé."""
    ...
