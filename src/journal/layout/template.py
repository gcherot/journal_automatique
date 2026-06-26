"""Chargement des gabarits (grilles fractionnaires) depuis ``templates/*.json``.

Un gabarit décrit, pour un nombre de photos donné, une liste de cellules dont les
rectangles sont exprimés en fractions (0..1) de la zone photos. Le solver convertit
ensuite ces fractions en millimètres et les ajuste aux ratios réels.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Cell:
    """Cellule d'un gabarit, en fractions (0..1) de la zone photos.

    Attributes:
        id: Identifiant de la cellule.
        x, y, w, h: Rectangle en fractions de la zone photos.
        prefer: Orientation préférée pour cette cellule
            (``"portrait" | "landscape" | "square" | "any"``).
    """

    id: str
    x: float
    y: float
    w: float
    h: float
    prefer: str = "any"


@dataclass(frozen=True)
class Template:
    """Gabarit complet pour un nombre de photos donné."""

    id: str
    photo_count: int
    cells: list[Cell]


def load_template(path: Path) -> Template:
    """Charge un gabarit depuis un fichier JSON."""
    data = json.loads(path.read_text(encoding="utf-8"))
    cells = [
        Cell(
            id=c["id"],
            x=c["x"],
            y=c["y"],
            w=c["w"],
            h=c["h"],
            prefer=c.get("prefer", "any"),
        )
        for c in data["cells"]
    ]
    return Template(id=data["id"], photo_count=data["photo_count"], cells=cells)


def load_templates(templates_dir: Path) -> dict[int, list[Template]]:
    """Charge tous les gabarits d'un dossier, indexés par nombre de photos."""
    by_count: dict[int, list[Template]] = {}
    for path in sorted(templates_dir.glob("*.json")):
        template = load_template(path)
        by_count.setdefault(template.photo_count, []).append(template)
    return by_count
