"""Export PowerPoint éditable via python-pptx (optionnel).

Reprend le même :class:`~journal.models.PageLayout` que le rendu PDF, mais produit
une présentation où textes et images restent modifiables. Utile pour des retouches
manuelles ponctuelles.
"""

from __future__ import annotations

from pathlib import Path

from journal.models import PageLayout
from journal.render.base import Renderer


class PptxRenderer(Renderer):
    """Moteur d'export PowerPoint (python-pptx)."""

    def render(self, pages: list[PageLayout], out_path: Path) -> Path:
        """Écrit les pages dans un fichier .pptx et renvoie son chemin."""
        ...
