"""Tests du rendu PDF (`journal.render.pdf`)."""

from __future__ import annotations

import pytest


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_pdf_is_created(tmp_path) -> None:
    """Le rendu écrit bien un fichier PDF non vide."""
    ...


@pytest.mark.skip(reason="squelette : logique non implémentée")
def test_pdf_has_one_page_per_layout(tmp_path) -> None:
    """Le PDF contient autant de pages que de PageLayout fournis."""
    ...
