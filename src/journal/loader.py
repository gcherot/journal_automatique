"""Chargement d'une activité depuis son dossier.

Un dossier d'activité contient :
- ``activite.toml`` : ``titre``, ``description`` (et éventuellement ``photos_dir``) ;
- un sous-dossier de photos (``photos/`` par défaut).

Un **journal** est un ensemble d'activités : on peut pointer soit un dossier
d'activité (une page), soit un dossier *parent* contenant plusieurs dossiers
d'activités (une page chacun, dans l'ordre des noms de dossiers, « 2 » avant « 10 » —
préfixez par ``01_``, ``02_``… pour imposer l'ordre ; l'application, elle,
nomme les dossiers « Activité 01 », « Activité 02 »…).
"""

from __future__ import annotations

import sys
from pathlib import Path

from journal.config import read_toml
from journal.fichiers import cle_naturelle
from journal.models import Activity, Cover

#: Nom du fichier descriptif d'une activité.
ACTIVITY_FILE = "activite.toml"

#: Nom du fichier descriptif de la page de couverture.
COVER_FILE = "couverture.toml"

#: Extensions d'images reconnues dans le dossier de photos.
SUPPORTED_IMAGE_SUFFIXES: frozenset[str] = frozenset(
    {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".heic", ".heif",
     ".tif", ".tiff", ".bmp", ".gif"}
)
#: Fichiers sans intérêt, ignorés sans avertissement (vignettes système, etc.).
_SILENT_IGNORES = {".ds_store", "thumbs.db", "desktop.ini", "activite.toml", "couverture.toml"}


def warn(message: str) -> None:
    """Affiche un avertissement (n'arrête pas la génération)."""
    print(f"⚠️  {message}", file=sys.stderr)


def find_activity_dirs(path: Path) -> list[Path]:
    """Renvoie les dossiers d'activités sous ``path``, dans l'ordre du journal.

    - Si ``path`` contient lui-même un ``activite.toml`` → une seule activité.
    - Sinon, ``path`` est traité comme un dossier parent : ses sous-dossiers
      directs contenant un ``activite.toml`` sont retournés, triés par nom
      (tri naturel : « Activité 2 » avant « Activité 10 »).

    Raises:
        FileNotFoundError: Si ``path`` n'existe pas.
    """
    path = path.resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {path}")
    if (path / ACTIVITY_FILE).is_file():
        return [path]
    found = []
    # Tri « naturel » : « Activité 2 » avant « Activité 10 ». L'ordre des pages ne
    # dépend QUE du nom des dossiers, jamais de la date des photos.
    for d in sorted(path.iterdir(), key=lambda d: cle_naturelle(d.name)):
        if not d.is_dir() or d.name.startswith("."):
            continue
        if (d / ACTIVITY_FILE).is_file():
            found.append(d)
        elif not (d / COVER_FILE).is_file() and _has_images(d):
            # Typiquement « activite.toml.txt » (extension cachée par Windows).
            warn(f"Dossier ignoré (pas de fichier {ACTIVITY_FILE}) : {d}")
    return found


def _has_images(folder: Path) -> bool:
    """Vrai si ``folder`` ou son sous-dossier ``photos`` contient des images."""
    for sub in (folder, folder / "photos"):
        if sub.is_dir() and any(
            f.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES for f in sub.iterdir()
        ):
            return True
    return False


def inherit_header(activity: Activity, classe: str = "", periode: str = "") -> Activity:
    """Complète ``classe`` / ``periode`` de l'activité depuis la couverture.

    Une valeur propre à l'activité reste prioritaire ; seuls les champs vides sont
    remplis avec les valeurs héritées (typiquement celles de la couverture). Évite
    de répéter la classe et la période dans chaque ``activite.toml``.
    """
    if not activity.classe:
        activity.classe = classe
    if not activity.periode:
        activity.periode = periode
    return activity


def find_cover_dir(path: Path) -> Path | None:
    """Renvoie le dossier de couverture sous ``path``, ou ``None`` s'il n'y en a pas.

    - Si ``path`` contient ``couverture.toml`` → ``path``.
    - Sinon, premier sous-dossier direct contenant ``couverture.toml`` (trié par nom).
    """
    path = path.resolve()
    if not path.is_dir():
        return None
    if (path / COVER_FILE).is_file():
        return path
    candidates = sorted(
        d for d in path.iterdir() if d.is_dir() and (d / COVER_FILE).is_file()
    )
    return candidates[0] if candidates else None


def load_cover(cover_dir: Path) -> Cover:
    """Lit un dossier de couverture (``couverture.toml`` + ``photos/``).

    Raises:
        FileNotFoundError: Si ``couverture.toml`` est absent.
        ValueError: Si le titre est manquant.
    """
    cover_dir = cover_dir.resolve()
    toml_path = cover_dir / COVER_FILE
    if not toml_path.is_file():
        raise FileNotFoundError(f"Fichier de couverture introuvable : {toml_path}")

    data = read_toml(toml_path)

    title = str(data.get("titre", "")).strip()
    if not title:
        raise ValueError(f"Le champ 'titre' est manquant dans {toml_path}")

    photos_dir = cover_dir / data.get("photos_dir", "photos")
    round_photo = _resolve_cover_file(cover_dir, data.get("photo_ronde"), photos_dir)
    logo = _resolve_cover_file(cover_dir, data.get("logo"), photos_dir)
    # Le logo et l'avatar ont leur propre place : ils ne vont pas dans la mosaïque.
    special = {p.resolve() for p in (round_photo, logo) if p is not None}
    photo_paths = [p for p in _find_photos(photos_dir) if p.resolve() not in special]
    if not photo_paths:
        warn(f"Couverture sans photo (dossier {photos_dir}) : mosaïque omise.")

    return Cover(
        title=title,
        photo_paths=photo_paths,
        source_dir=cover_dir,
        subtitle=str(data.get("sous_titre", "")).strip(),
        number=str(data.get("numero", "")).strip(),
        ecole=str(data.get("ecole", "")).strip(),
        classe=str(data.get("classe", "")).strip(),
        periode=str(data.get("periode", "")).strip(),
        summary=str(data.get("sommaire", "")).strip(),
        round_photo=round_photo,
        logo=logo,
    )


def _resolve_cover_file(cover_dir: Path, value, photos_dir: Path) -> Path | None:
    """Résout un fichier image optionnel de la couverture (avatar, logo).

    Cherche ``value`` relativement au dossier de couverture puis au dossier photos.

    Raises:
        ValueError: Si ``value`` est renseigné mais introuvable.
    """
    if not value:
        return None
    name = str(value).strip()
    for candidate in (cover_dir / name, photos_dir / name, Path(name)):
        if candidate.is_file():
            return candidate
    raise ValueError(f"Fichier de couverture introuvable : {name}")


def load_activity(activity_dir: Path) -> Activity:
    """Lit un dossier d'activité et renvoie une :class:`Activity`.

    Args:
        activity_dir: Dossier contenant ``activite.toml`` et les photos.

    Returns:
        L'activité chargée (titre, description, chemins des photos).

    Raises:
        FileNotFoundError: Si ``activite.toml`` est absent.
        ValueError: Si le titre est manquant ou si aucune photo n'est trouvée.
    """
    activity_dir = activity_dir.resolve()
    toml_path = activity_dir / ACTIVITY_FILE
    if not toml_path.is_file():
        raise FileNotFoundError(f"Fichier d'activité introuvable : {toml_path}")

    data = read_toml(toml_path)

    title = str(data.get("titre", "")).strip()
    if not title:
        raise ValueError(f"Le champ 'titre' est manquant dans {toml_path}")
    description = str(data.get("description", "")).strip()

    photos_dirname = data.get("photos_dir", "photos")
    photos_dir = activity_dir / photos_dirname
    photo_paths = _find_photos(photos_dir)
    if not photo_paths:
        raise ValueError(f"Aucune photo trouvée dans {photos_dir}")

    return Activity(
        title=title,
        description=description,
        photo_paths=photo_paths,
        source_dir=activity_dir,
        domaine=str(data.get("domaine", "")).strip(),
        competences=str(data.get("competences", "")).strip(),
        classe=str(data.get("classe", "")).strip(),
        periode=str(data.get("periode", "")).strip(),
    )


def _find_photos(photos_dir: Path) -> list[Path]:
    """Liste (triée par nom) les photos d'un dossier.

    Ignore les fichiers cachés (``._IMG.jpg`` créés par macOS sur les clés USB,
    ``~$…``). Les autres fichiers non reconnus et les sous-dossiers sont signalés
    par un avertissement : une photo ne doit jamais disparaître sans prévenir.
    """
    if not photos_dir.is_dir():
        return []
    photos: list[Path] = []
    for p in sorted(photos_dir.iterdir()):
        name = p.name
        if name.startswith((".", "~$")) or name.lower() in _SILENT_IGNORES:
            continue
        if p.is_dir():
            warn(
                "Sous-dossier ignoré (placez les photos directement dans "
                f"{photos_dir.name}/) : {p}"
            )
        elif p.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES:
            photos.append(p)
        else:
            warn(f"Fichier ignoré (format non reconnu) : {p}")
    return photos
