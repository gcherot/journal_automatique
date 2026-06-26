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
        """Écrit les pages dans un fichier .pptx et renvoie son chemin.

        Export prévu pour une version ultérieure (retouche manuelle). Le contrat
        :class:`~journal.models.PageLayout` étant commun au PDF, l'implémentation
        consistera à transposer chaque rectangle mm en formes python-pptx.
        """
        raise NotImplementedError(
            "L'export PPTX n'est pas encore implémenté (prévu après le rendu PDF)."
        )
