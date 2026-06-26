"""Détection de la zone importante d'une photo.

Combine deux signaux pour éviter de recadrer les éléments importants :
- détection de visages (OpenCV) ;
- carte de saillance / point d'intérêt (smartcrop ou saillance OpenCV).

Le résultat est une boîte en fractions (0..1) de l'image, à préserver lors du
recadrage.
"""

from __future__ import annotations

from pathlib import Path

from journal.models import Rect

# OpenCV est une dépendance optionnelle : en son absence, la saillance est
# simplement désactivée (le recadrage retombe alors sur un centrage géométrique).
try:  # pragma: no cover - dépend de l'environnement
    import cv2

    _HAAR_PATH = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    _FACE_CASCADE = cv2.CascadeClassifier(_HAAR_PATH)
    _CV2_AVAILABLE = not _FACE_CASCADE.empty()
except Exception:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]
    _FACE_CASCADE = None
    _CV2_AVAILABLE = False


def detect_salient_box(path: Path) -> Rect | None:
    """Renvoie la zone importante d'une photo, ou ``None`` si indéterminée.

    La heuristique privilégie les visages (les « éléments importants » d'une photo
    de classe). En l'absence de visage détecté — ou si OpenCV n'est pas installé —
    renvoie ``None`` et le recadrage se contentera d'un centrage géométrique.

    Args:
        path: Chemin de l'image.

    Returns:
        Un :class:`~journal.models.Rect` en fractions (0..1) englobant la zone à
        préserver, ou ``None``.
    """
    faces = detect_faces(path)
    if not faces:
        return None
    return _bounding_box(faces)


def detect_faces(path: Path) -> list[Rect]:
    """Détecte les visages et renvoie leurs boîtes en fractions (0..1)."""
    if not _CV2_AVAILABLE:
        return []

    image = cv2.imread(str(path))
    if image is None:
        return []

    height, width = image.shape[:2]
    if width == 0 or height == 0:
        return []

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    detections = _FACE_CASCADE.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24)
    )
    return [
        Rect(x / width, y / height, w / width, h / height)
        for (x, y, w, h) in detections
    ]


def _bounding_box(boxes: list[Rect]) -> Rect:
    """Boîte englobante (en fractions) d'un ensemble de rectangles."""
    x0 = min(b.x for b in boxes)
    y0 = min(b.y for b in boxes)
    x1 = max(b.x + b.w for b in boxes)
    y1 = max(b.y + b.h for b in boxes)
    return Rect(x0, y0, x1 - x0, y1 - y0)
