"""Modèles de données partagés par tout le pipeline.

Ces structures forment le « contrat » entre les étapes. En particulier
:class:`PageLayout` est la représentation intermédiaire (sérialisable en JSON)
produite par le moteur de layout et consommée par les moteurs de rendu (PDF, PPTX).

Conventions d'unités :
- les positions/tailles d'une activité en mémoire restent en millimètres (mm) ;
- l'origine du repère page est le coin **haut-gauche**, x vers la droite, y vers le bas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path


class Orientation(str, Enum):
    """Orientation d'une photo, déduite de son ratio largeur/hauteur."""

    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"
    SQUARE = "square"


# --------------------------------------------------------------------------- #
# Entrée
# --------------------------------------------------------------------------- #
@dataclass
class Activity:
    """Une activité = une page du journal.

    Attributes:
        title: Phrase d'accroche (en gras) en tête de la colonne de texte.
        description: Corps de texte de l'activité.
        photo_paths: Chemins des photographies (ordre indifférent).
        source_dir: Dossier d'origine de l'activité (pour les chemins relatifs).
        domaine: Domaine d'apprentissage affiché dans l'encadré d'en-tête
            (ex. « Explorer le monde. »). Optionnel.
        competences: Compétences travaillées, sous le domaine dans l'encadré.
        classe: Mention de classe en en-tête (ex. « Classe de TPS PS »).
        periode: Période affichée en haut à droite (ex. « Mars avril 2026 »).
    """

    title: str
    description: str
    photo_paths: list[Path]
    source_dir: Path
    domaine: str = ""
    competences: str = ""
    classe: str = ""
    periode: str = ""


@dataclass
class Cover:
    """Page de couverture du journal.

    Attributes:
        title: Titre du journal (ex. « JOURNAL DE CLASSE »).
        subtitle: Sous-titre (ex. « Voilà le printemps ! »).
        number: Numéro du journal affiché après le titre (optionnel).
        ecole: Nom de l'école, en tête à gauche (optionnel).
        classe: Mention de classe, en tête au centre (optionnel).
        periode: Période, en tête à droite (optionnel).
        summary: Texte du bandeau de gauche (sommaire), paragraphes séparés par des
            lignes vides (optionnel).
        photo_paths: Photos de la couverture (typiquement 5 à 15).
        source_dir: Dossier d'origine de la couverture.
    """

    title: str
    photo_paths: list[Path]
    source_dir: Path
    subtitle: str = ""
    number: str = ""
    ecole: str = ""
    classe: str = ""
    periode: str = ""
    summary: str = ""
    round_photo: Path | None = None  # avatar rond du bandeau (tête d'un nouvel élève)
    logo: Path | None = None  # logo de l'école (haut de page)


# --------------------------------------------------------------------------- #
# Géométrie
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Rect:
    """Rectangle axis-aligned. Unité homogène au contexte (mm ou fraction)."""

    x: float
    y: float
    w: float
    h: float

    @property
    def ratio(self) -> float:
        """Ratio largeur/hauteur (``w / h``)."""
        return self.w / self.h if self.h else 0.0

    def area(self) -> float:
        """Surface du rectangle (``w * h``)."""
        return self.w * self.h


@dataclass(frozen=True)
class CropBox:
    """Zone conservée d'une photo après recadrage, en fractions (0..1) de l'image.

    ``(0, 0, 1, 1)`` signifie « aucun recadrage ». La surface retirée doit rester
    sous le seuil ``max_crop_ratio`` de la configuration.
    """

    x: float = 0.0
    y: float = 0.0
    w: float = 1.0
    h: float = 1.0

    def removed_ratio(self) -> float:
        """Part de surface retirée par le recadrage (0.0 = intact)."""
        return 1.0 - (self.w * self.h)


# --------------------------------------------------------------------------- #
# Analyse image (sortie de `imaging`)
# --------------------------------------------------------------------------- #
@dataclass
class PhotoInfo:
    """Résultat de l'analyse d'une photo.

    Attributes:
        path: Chemin du fichier image.
        width_px: Largeur en pixels (après prise en compte de l'orientation EXIF).
        height_px: Hauteur en pixels (après prise en compte de l'orientation EXIF).
        orientation: Orientation déduite du ratio.
        saliency_box: Zone importante à préserver (fractions 0..1), si détectée
            (boîte englobant toutes les têtes).
        faces: Têtes détectées, une boîte par tête (fractions 0..1).
        content_cols: Profil de « contenu » par colonne (somme 1), cf.
            :func:`journal.imaging.saliency.content_profiles`.
        content_rows: Idem par ligne.
        taken_at: Date de prise de vue (EXIF), ou ``None`` si inconnue.
    """

    path: Path
    width_px: int
    height_px: int
    orientation: Orientation
    saliency_box: Rect | None = None
    faces: list[Rect] = field(default_factory=list)
    content_cols: list[float] | None = None
    content_rows: list[float] | None = None
    taken_at: datetime | None = None

    @property
    def ratio(self) -> float:
        """Ratio largeur/hauteur en pixels."""
        return self.width_px / self.height_px if self.height_px else 0.0


# --------------------------------------------------------------------------- #
# Sortie du layout
# --------------------------------------------------------------------------- #
@dataclass
class PlacedPhoto:
    """Une photo placée dans une cellule de la page.

    Attributes:
        path: Chemin de l'image source.
        rect_mm: Rectangle occupé sur la page, en millimètres.
        crop: Recadrage appliqué à l'image source (fractions 0..1).
        circle: Si vrai, l'image est rognée en cercle (ex. avatar du bandeau).
        contain: Si vrai, l'image est contenue sans remplir (ex. logo) ; sinon
            elle remplit son rectangle.
    """

    path: Path
    rect_mm: Rect
    crop: CropBox = field(default_factory=CropBox)
    circle: bool = False
    contain: bool = False


@dataclass
class TextBlock:
    """Bloc de texte positionné.

    Attributes:
        text: Contenu textuel.
        rect_mm: Rectangle d'ancrage (x, y = coin haut-gauche ; w = largeur de
            retour à la ligne ; h indicatif).
        role: Rôle de style (ex. ``"domaine"``, ``"title"``, ``"cover_title"``…).
        align: Alignement horizontal (``"left" | "right" | "center"``). Pour
            ``"right"``, ``rect_mm.x`` désigne le bord droit d'ancrage ; pour
            ``"center"``, le centre horizontal.
        size_pt: Taille de police imposée (pt), ou ``None`` pour celle du thème.
            Sert à réduire un texte trop long pour sa place (ex. une classe
            longue qui toucherait la période).
    """

    text: str
    rect_mm: Rect
    role: str
    align: str = "left"
    size_pt: float | None = None


@dataclass
class Panel:
    """Rectangle de fond (encadré, bandeau, filet) dessiné sous les textes.

    Attributes:
        rect_mm: Rectangle en millimètres.
        color: Clé de couleur du thème (ex. ``"header_box"``, ``"cover_band"``).
        radius_mm: Rayon d'arrondi des coins (0 = coins droits).
        border: Trace un fin liseré si vrai.
    """

    rect_mm: Rect
    color: str = "header_box"
    radius_mm: float = 0.0
    border: bool = False


@dataclass
class PageLayout:
    """Représentation intermédiaire complète d'une page, prête à être rendue.

    C'est le contrat sérialisable en JSON entre `layout` et `render`.

    Attributes:
        width_mm: Largeur de la page.
        height_mm: Hauteur de la page.
        texts: Blocs de texte (en-tête, accroche, description).
        photos: Photos placées avec leur recadrage éventuel.
        panels: Rectangles de fond (encadré, bandeau, filets).
        numbered: Si vrai, la page reçoit un numéro de page (faux pour la couverture).
        template_id: Identifiant du moteur/gabarit retenu (traçabilité/debug).
        score: Note de composition (debug), si applicable.
    """

    width_mm: float
    height_mm: float
    texts: list[TextBlock] = field(default_factory=list)
    photos: list[PlacedPhoto] = field(default_factory=list)
    panels: list[Panel] = field(default_factory=list)
    numbered: bool = True
    template_id: str | None = None
    score: float | None = None

    def to_dict(self) -> dict:
        """Sérialise le layout en dictionnaire JSON-compatible."""
        return {
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
            "template_id": self.template_id,
            "score": self.score,
            "numbered": self.numbered,
            "panels": [
                {
                    "rect_mm": [p.rect_mm.x, p.rect_mm.y, p.rect_mm.w, p.rect_mm.h],
                    "color": p.color,
                    "radius_mm": p.radius_mm,
                    "border": p.border,
                }
                for p in self.panels
            ],
            "texts": [
                {
                    "text": t.text,
                    "role": t.role,
                    "align": t.align,
                    "size_pt": t.size_pt,
                    "rect_mm": [t.rect_mm.x, t.rect_mm.y, t.rect_mm.w, t.rect_mm.h],
                }
                for t in self.texts
            ],
            "photos": [
                {
                    "path": str(p.path),
                    "rect_mm": [p.rect_mm.x, p.rect_mm.y, p.rect_mm.w, p.rect_mm.h],
                    "crop": [p.crop.x, p.crop.y, p.crop.w, p.crop.h],
                    "circle": p.circle,
                    "contain": p.contain,
                }
                for p in self.photos
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> PageLayout:
        """Reconstruit un :class:`PageLayout` depuis un dictionnaire JSON."""
        texts = [
            TextBlock(
                text=t["text"],
                rect_mm=Rect(*t["rect_mm"]),
                role=t["role"],
                align=t.get("align", "left"),
                size_pt=t.get("size_pt"),
            )
            for t in data.get("texts", [])
        ]
        photos = [
            PlacedPhoto(
                path=Path(p["path"]),
                rect_mm=Rect(*p["rect_mm"]),
                crop=CropBox(*p.get("crop", [0.0, 0.0, 1.0, 1.0])),
                circle=p.get("circle", False),
                contain=p.get("contain", False),
            )
            for p in data.get("photos", [])
        ]
        panels = [
            Panel(
                rect_mm=Rect(*p["rect_mm"]),
                color=p.get("color", "header_box"),
                radius_mm=p.get("radius_mm", 0.0),
                border=p.get("border", False),
            )
            for p in data.get("panels", [])
        ]
        return cls(
            width_mm=data["width_mm"],
            height_mm=data["height_mm"],
            texts=texts,
            photos=photos,
            panels=panels,
            numbered=data.get("numbered", True),
            template_id=data.get("template_id"),
            score=data.get("score"),
        )
