"""Rendu PDF imprimable via ReportLab.

Dessine chaque :class:`~journal.models.PageLayout` sur une page A4 : titre et
description aux zones fixes, puis chaque photo dans son rectangle en appliquant le
recadrage (:class:`~journal.models.CropBox`) et le thème (polices, couleurs, liseré).
"""

from __future__ import annotations

from pathlib import Path

from journal.models import PageLayout, PlacedPhoto, TextBlock
from journal.render.base import Renderer


class PdfRenderer(Renderer):
    """Moteur de rendu PDF (ReportLab)."""

    def render(self, pages: list[PageLayout], out_path: Path) -> Path:
        """Écrit les pages dans un PDF unique et renvoie son chemin."""
        ...

    def _draw_text(self, canvas, block: TextBlock) -> None:
        """Dessine un bloc de texte (titre ou description) dans son rectangle."""
        ...

    def _draw_photo(self, canvas, photo: PlacedPhoto) -> None:
        """Dessine une photo recadrée dans son rectangle millimétrique."""
        ...
