"""Interface commune des moteurs de rendu.

Un moteur de rendu transforme un (ou plusieurs) :class:`~journal.models.PageLayout`
en fichier de sortie. Tous les moteurs travaillent en millimètres, comme le layout.
"""

from __future__ import annotations

import abc
from pathlib import Path

from journal.config import ThemeConfig
from journal.models import PageLayout


class Renderer(abc.ABC):
    """Base abstraite d'un moteur de rendu."""

    def __init__(self, theme: ThemeConfig) -> None:
        self.theme = theme

    @abc.abstractmethod
    def render(self, pages: list[PageLayout], out_path: Path) -> Path:
        """Rend une ou plusieurs pages vers ``out_path`` et renvoie le chemin écrit."""
        ...
