"""Mesure des photos : dimensions, orientation, date de prise de vue, zones à garder.

Chaque photo n'est ouverte **qu'une fois** : on corrige l'orientation EXIF (photo
prise tablette tournée), puis on mesure tout ce dont la mise en page a besoin.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from journal.imaging import saliency
from journal.models import Orientation, PhotoInfo

# Photos HEIC (format par défaut des iPad / iPhone) : lisibles si pillow-heif est
# installé (dépendance du projet). Sans lui, on le signalera à l'ouverture.
try:  # pragma: no cover - dépend de l'environnement
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

#: Tolérance autour de 1.0 en deçà de laquelle une photo est considérée carrée.
SQUARE_TOLERANCE: float = 0.05

# Balises EXIF de date (par ordre de préférence).
_EXIF_IFD = 0x8769
_DATE_TIME_ORIGINAL = 36867  # date de prise de vue
_DATE_TIME_DIGITIZED = 36868
_ORIENTATION = 274          # balise d'orientation (rotation de l'image)
_DATE_TIME = 306             # date de dernière modification par l'appareil


def analyze_photo(path: Path, detect_saliency: bool = True) -> PhotoInfo:
    """Analyse une photo et renvoie ses caractéristiques.

    Args:
        path: Chemin de l'image.
        detect_saliency: Si vrai, repère aussi les têtes et le contenu (recadrage
            intelligent). Désactivable pour accélérer les tests.

    Returns:
        Un :class:`~journal.models.PhotoInfo`.

    Raises:
        ValueError: Si le fichier n'est pas une image lisible (message explicite
            avec le nom du fichier, pour que l'utilisateur sache laquelle retirer).
    """
    try:
        with Image.open(path) as raw:
            taken_at = _exif_date(raw)
            # Dimensions « vues à l'écran » : une photo tablette prise en portrait
            # est souvent stockée en paysage + une balise EXIF « tourner de 90° ».
            width_px, height_px = raw.size
            if raw.getexif().get(_ORIENTATION) in (5, 6, 7, 8):
                width_px, height_px = height_px, width_px
            faces: list = []
            cols = rows = None
            if detect_saliency:
                raw.draft("RGB", (1600, 1600))  # lecture JPEG réduite : bien plus rapide
                img = ImageOps.exif_transpose(raw)
                faces = saliency.detect_faces(img)
                cols, rows = saliency.content_profiles(img)
    except (UnidentifiedImageError, OSError) as exc:
        hint = ""
        if path.suffix.lower() in (".heic", ".heif"):
            hint = " (format HEIC : installez « pillow-heif »)"
        raise ValueError(f"Photo illisible : {path}{hint}") from exc

    return PhotoInfo(
        path=path,
        width_px=width_px,
        height_px=height_px,
        orientation=classify_orientation(width_px, height_px),
        saliency_box=saliency.bounding_box(faces),
        faces=faces,
        content_cols=cols,
        content_rows=rows,
        taken_at=taken_at,
    )


def analyze_all(paths: list[Path], detect_saliency: bool = True) -> list[PhotoInfo]:
    """Analyse une liste de photos (l'ordre d'entrée est conservé).

    Raises:
        ValueError: Si des photos sont illisibles ; **toutes** sont listées d'un
            coup, pour pouvoir les corriger en une seule fois.
    """
    infos: list[PhotoInfo] = []
    errors: list[str] = []
    for path in paths:
        try:
            infos.append(analyze_photo(path, detect_saliency=detect_saliency))
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        raise ValueError("\n".join(errors) + "\nRemplacez ou retirez ces fichiers, puis relancez.")
    return infos


def sort_chronologically(photos: list[PhotoInfo]) -> list[PhotoInfo]:
    """Trie les photos par date de prise de vue (les plus anciennes d'abord).

    Une photo sans date EXIF prend la date de modification de son fichier ; le nom
    du fichier départage les égalités. Le tri est stable : deux photos prises à la
    même seconde gardent l'ordre de leurs noms.
    """

    def key(photo: PhotoInfo) -> tuple[datetime, str]:
        when = photo.taken_at
        if when is None:
            try:
                when = datetime.fromtimestamp(photo.path.stat().st_mtime)
            except OSError:
                when = datetime.max
        return when, photo.path.name.lower()

    return sorted(photos, key=key)


def classify_orientation(width_px: int, height_px: int) -> Orientation:
    """Déduit l'orientation à partir des dimensions en pixels."""
    if height_px <= 0:
        return Orientation.SQUARE
    ratio = width_px / height_px
    if abs(ratio - 1.0) <= SQUARE_TOLERANCE:
        return Orientation.SQUARE
    return Orientation.LANDSCAPE if ratio > 1.0 else Orientation.PORTRAIT


def _exif_date(img: Image.Image) -> datetime | None:
    """Date de prise de vue lue dans l'EXIF, ou ``None``."""
    try:
        exif = img.getexif()
        sub = exif.get_ifd(_EXIF_IFD)
        for value in (sub.get(_DATE_TIME_ORIGINAL), sub.get(_DATE_TIME_DIGITIZED),
                      exif.get(_DATE_TIME)):
            if value:
                return datetime.strptime(str(value).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:  # EXIF absent ou mal formé : simplement pas de date
        return None
    return None
