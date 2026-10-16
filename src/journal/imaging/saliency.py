"""Repérage de ce qu'il ne faut pas couper dans une photo.

Deux signaux complémentaires, tous deux exprimés en fractions (0..1) de l'image
**telle qu'on la voit à l'écran** (orientation EXIF déjà appliquée) :

1. **Les visages** (OpenCV, si installé) : détecteurs de face *et* de profil, car
   les enfants sont rarement photographiés bien de face. Chaque visage détecté est
   **agrandi** pour couvrir toute la tête (cheveux, menton) avec une petite marge.
2. **Le « contenu »** (Pillow seul, toujours disponible) : un profil d'énergie des
   contours par ligne et par colonne. Les zones vides (mur, table, ciel) ont peu
   d'énergie ; un livre ou un dessin en a beaucoup. Le recadrage s'en sert pour
   rogner de préférence là où il n'y a rien d'intéressant.
"""

from __future__ import annotations

from PIL import Image, ImageFilter

from journal.models import Rect

import sys

# OpenCV est optionnel : sans lui, seuls les profils de contenu sont utilisés.
try:  # pragma: no cover - dépend de l'environnement
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover - OpenCV absent : cas prévu, sans message
    cv2 = None  # type: ignore[assignment]
try:  # pragma: no cover - dépend de l'environnement
    if cv2 is None:
        raise ImportError

    _FRONTAL = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    _PROFILE = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")
    CV2_AVAILABLE = not _FRONTAL.empty()
    if not CV2_AVAILABLE:
        raise RuntimeError("modèle de visages introuvable")
except Exception as _exc:  # pragma: no cover
    if cv2 is not None:
        # OpenCV est installé mais inutilisable (ex. : version 5 sans détecteur
        # Haar) : on prévient, sinon les têtes seraient moins bien protégées
        # sans que personne ne le sache.
        print(
            "⚠️  Détection des visages indisponible (OpenCV "
            f"{getattr(cv2, '__version__', '?')} : {_exc}). Le recadrage protège "
            "quand même le haut des photos.",
            file=sys.stderr,
        )
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    _FRONTAL = _PROFILE = None
    CV2_AVAILABLE = False

#: Côté (px) de l'image réduite utilisée pour la détection de visages.
_FACE_DETECT_SIZE = 1200
#: Nombre de cases des profils de contenu (lignes / colonnes).
PROFILE_BINS = 64

# Agrandissement d'une boîte « visage » pour couvrir toute la tête.
# Haar encadre les yeux → menton ; on ajoute le front et les cheveux au-dessus,
# un peu de menton en dessous et une marge sur les côtés.
_HEAD_TOP = 0.7     # × hauteur du visage, ajouté au-dessus
_HEAD_BOTTOM = 0.3  # × hauteur du visage, ajouté en dessous
_HEAD_SIDES = 0.3   # × largeur du visage, ajouté de chaque côté


def detect_faces(image: Image.Image) -> list[Rect]:
    """Détecte les visages (face + profils) et renvoie les **têtes** en fractions.

    Args:
        image: Image Pillow déjà orientée (EXIF appliqué).

    Returns:
        Une boîte par tête détectée, agrandie et bornée à l'image. Liste vide si
        OpenCV n'est pas installé ou si aucun visage n'est trouvé.
    """
    if not CV2_AVAILABLE:
        return []

    small = image.convert("L")
    small.thumbnail((_FACE_DETECT_SIZE, _FACE_DETECT_SIZE))
    gray = np.asarray(small)
    height, width = gray.shape[:2]
    if width == 0 or height == 0:
        return []
    gray = cv2.equalizeHist(gray)
    min_side = max(20, min(width, height) // 30)
    params = dict(scaleFactor=1.1, minNeighbors=5, minSize=(min_side, min_side))

    boxes: list[tuple[int, int, int, int]] = list(_FRONTAL.detectMultiScale(gray, **params))
    if _PROFILE is not None and not _PROFILE.empty():
        # Profil gauche, puis profil droit via l'image retournée.
        boxes += list(_PROFILE.detectMultiScale(gray, **params))
        flipped = cv2.flip(gray, 1)
        for x, y, w, h in _PROFILE.detectMultiScale(flipped, **params):
            boxes.append((width - x - w, y, w, h))

    return [_to_head(x, y, w, h, width, height) for (x, y, w, h) in boxes]


def _to_head(x: float, y: float, w: float, h: float, width: int, height: int) -> Rect:
    """Agrandit une boîte visage (pixels) en boîte tête (fractions, bornée)."""
    x0 = max(0.0, x - _HEAD_SIDES * w) / width
    x1 = min(float(width), x + w + _HEAD_SIDES * w) / width
    y0 = max(0.0, y - _HEAD_TOP * h) / height
    y1 = min(float(height), y + h + _HEAD_BOTTOM * h) / height
    return Rect(x0, y0, x1 - x0, y1 - y0)


def content_profiles(image: Image.Image) -> tuple[list[float], list[float]]:
    """Profils d'énergie des contours, normalisés (somme = 1).

    Args:
        image: Image Pillow déjà orientée.

    Returns:
        ``(colonnes, lignes)`` : deux listes de :data:`PROFILE_BINS` valeurs. La
        valeur d'une case indique la quantité de détails dans cette bande verticale
        (colonnes) ou horizontale (lignes) de l'image.
    """
    small = image.convert("L").resize((PROFILE_BINS, PROFILE_BINS))
    edges = small.filter(ImageFilter.FIND_EDGES)
    pixels = edges.tobytes()  # mode « L » : un octet par pixel
    n = PROFILE_BINS
    # On ignore la bordure d'un pixel : FIND_EDGES y produit des artefacts.
    cols = [0.0] * n
    rows = [0.0] * n
    for j in range(1, n - 1):
        for i in range(1, n - 1):
            v = pixels[j * n + i]
            cols[i] += v
            rows[j] += v
    return _normalize(cols), _normalize(rows)


def _normalize(values: list[float]) -> list[float]:
    total = sum(values)
    if total <= 0:
        return [1.0 / len(values)] * len(values)  # image uniforme : pas d'avis
    return [v / total for v in values]


def bounding_box(boxes: list[Rect]) -> Rect | None:
    """Boîte englobante (en fractions) d'un ensemble de rectangles, ou ``None``."""
    if not boxes:
        return None
    x0 = min(b.x for b in boxes)
    y0 = min(b.y for b in boxes)
    x1 = max(b.x + b.w for b in boxes)
    y1 = max(b.y + b.h for b in boxes)
    return Rect(x0, y0, x1 - x0, y1 - y0)
