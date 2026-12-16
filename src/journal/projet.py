"""Gestion d'un journal sans manipuler les dossiers à la main.

C'est la « logique » de l'application graphique (:mod:`journal.gui`) : créer un
journal, ajouter / supprimer / réordonner des pages, saisir les textes, ajouter
des photos. Tout reste enregistré dans la **même organisation de dossiers** que
celle lue par le générateur, si bien qu'un journal créé avec l'application peut
aussi être produit par les lanceurs ou la ligne de commande, et inversement :

    Mon journal/
    ├── 00_couverture/     couverture.toml + photos/ (+ logo, photo ronde)
    ├── Activité 1/        activite.toml + photos/
    ├── Activité 2/        activite.toml + photos/
    ├── .corbeille/        pages et photos retirées (récupérables)
    ├── journal.pdf        ← généré
    └── journal.pptx       ← généré

Les dossiers d'activités s'appellent « Activité 1 », « Activité 2 »… : l'ordre
des pages du journal est celui de ces numéros (jamais la date des photos).
Réordonner les pages renomme donc les dossiers. À l'intérieur d'une page, les
photos sont rangées par date de prise de vue.

Rien n'est jamais effacé : une page ou une photo retirée part dans ``.corbeille``.
Les photos ajoutées sont **copiées** (l'original reste en place) en conservant
leur date, ce qui préserve l'ordre chronologique.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from journal.config import read_toml
from journal.fichiers import (
    FichierOccupe,
    cle_naturelle,
    deplacer,
    meme_contenu,
    verifier_libres,
)
from journal.loader import ACTIVITY_FILE, COVER_FILE, SUPPORTED_IMAGE_SUFFIXES

#: Sous-dossier des photos d'une page.
PHOTOS_DIR = "photos"
#: Dossier (caché) où partent les pages et photos retirées.
TRASH_DIR = ".corbeille"
#: Nom du dossier de couverture.
COVER_FOLDER = "00_couverture"
#: Nom des dossiers d'activités : « Activité 1 », « Activité 2 »…
ACTIVITY_FOLDER = "Activité {n}"
#: Nom des fichiers générés, dans le dossier du journal.
PDF_NAME = "journal.pdf"


@dataclass(frozen=True)
class Field:
    """Un champ de saisie : clé dans le .toml, libellé affiché, texte long ou non."""

    key: str
    label: str
    multiline: bool = False
    help: str = ""


#: Champs d'une page d'activité, dans l'ordre d'affichage.
ACTIVITY_FIELDS: tuple[Field, ...] = (
    Field("titre", "Accroche (en gras)", help="Obligatoire. Phrase d'introduction."),
    Field("description", "Description", multiline=True),
    Field("domaine", "Domaine", help="Encadré en haut à gauche."),
    Field("competences", "Compétences", multiline=True),
    Field("classe", "Classe", help="Vide : reprise de la couverture."),
    Field("periode", "Période", help="Vide : reprise de la couverture."),
)

#: Champs de la couverture, dans l'ordre d'affichage.
COVER_FIELDS: tuple[Field, ...] = (
    Field("titre", "Titre du journal", help="Obligatoire."),
    Field("numero", "Numéro d'édition"),
    Field("sous_titre", "Sous-titre"),
    Field("ecole", "École"),
    Field("classe", "Classe", help="Reprise sur toutes les pages."),
    Field("periode", "Période", help="Reprise sur toutes les pages."),
    Field("sommaire", "Texte du bandeau (sommaire)", multiline=True),
)


# --------------------------------------------------------------------------- #
# Une page
# --------------------------------------------------------------------------- #
@dataclass
class Page:
    """Une page du journal (couverture ou activité), stockée dans un dossier."""

    folder: Path
    is_cover: bool
    values: dict[str, str] = field(default_factory=dict)
    #: Autres clés du .toml (ex. ``photos_dir``), conservées telles quelles.
    _extra: dict = field(default_factory=dict, repr=False)

    # -- Lecture ------------------------------------------------------------ #
    @classmethod
    def load(cls, folder: Path) -> Page:
        """Lit la page contenue dans ``folder``."""
        is_cover = (folder / COVER_FILE).is_file()
        data = read_toml(folder / (COVER_FILE if is_cover else ACTIVITY_FILE))
        keys = {f.key for f in (COVER_FIELDS if is_cover else ACTIVITY_FIELDS)}
        values = {k: str(v).strip() for k, v in data.items() if k in keys}
        extra = {k: v for k, v in data.items() if k not in keys}
        return cls(folder=folder, is_cover=is_cover, values=values, _extra=extra)

    @property
    def fields(self) -> tuple[Field, ...]:
        return COVER_FIELDS if self.is_cover else ACTIVITY_FIELDS

    @property
    def toml_path(self) -> Path:
        return self.folder / (COVER_FILE if self.is_cover else ACTIVITY_FILE)

    @property
    def photos_dir(self) -> Path:
        return self.folder / str(self._extra.get("photos_dir", PHOTOS_DIR))

    @property
    def label(self) -> str:
        """Nom affiché dans la liste des pages."""
        if self.is_cover:
            return "Couverture"
        return self.values.get("titre") or "(activité sans titre)"

    def photos(self, chronological: bool = False) -> list[Path]:
        """Photos de la page (hors logo et photo ronde).

        Args:
            chronological: Trier par date de prise de vue (ordre du journal) plutôt
                que par nom de fichier.
        """
        if chronological:
            return _by_date(self.photos())
        if not self.photos_dir.is_dir():
            return []
        special = {self.special_image("logo"), self.special_image("photo_ronde")}
        return sorted(
            p for p in self.photos_dir.iterdir()
            if p.is_file() and not p.name.startswith((".", "~$"))
            and p.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES and p not in special
        )

    def special_image(self, key: str) -> Path | None:
        """Chemin du logo (``logo``) ou de l'avatar (``photo_ronde``) de couverture."""
        name = str(self._extra.get(key, "")).strip()
        if not name:
            return None
        for candidate in (self.folder / name, self.photos_dir / name):
            if candidate.is_file():
                return candidate
        return None

    # -- Modification -------------------------------------------------------- #
    def save(self) -> None:
        """Écrit le fichier .toml de la page (textes + réglages conservés)."""
        lines = [
            "# Page du journal — fichier écrit par l'application « Journal de classe ».",
            "# Il peut aussi être modifié à la main (texte entre guillemets).",
            "",
        ]
        for f in self.fields:
            value = self.values.get(f.key, "").strip()
            if value:
                lines.append(f"{f.key} = {_toml_string(value)}")
        for key, value in self._extra.items():
            lines.append(f"{key} = {_toml_value(value)}")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.toml_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def add_photos(self, sources: list[Path]) -> list[Path]:
        """Copie des photos dans la page (les originaux ne bougent pas).

        Une photo **déjà présente dans la page** (même contenu) n'est pas copiée une
        seconde fois : ajouter deux fois les mêmes photos ne crée pas de doublons.
        Une photo différente portant le même nom reçoit un suffixe
        (``IMG_0001 (2).jpg``). Les formats inconnus sont ignorés.

        Returns:
            Les chemins des copies créées (sans les photos déjà présentes).
        """
        self.photos_dir.mkdir(parents=True, exist_ok=True)
        added: list[Path] = []
        existing = self.photos()
        for src in sources:
            src = Path(src)
            if not src.is_file() or src.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
                continue
            if any(
                p.stat().st_size == src.stat().st_size and meme_contenu(p, src)
                for p in existing + added
            ):
                continue  # déjà dans la page : pas de doublon
            dest = _unique_path(self.photos_dir / src.name)
            shutil.copy2(src, dest)  # copy2 garde la date : utile au tri chronologique
            added.append(dest)
        return added

    def remove_photo(self, photo: Path, trash: Path) -> Path:
        """Retire une photo de la page (déplacée dans la corbeille du journal)."""
        trash.mkdir(parents=True, exist_ok=True)
        dest = _unique_path(trash / f"{self.folder.name}__{photo.name}")
        return deplacer(photo, dest, f"retirer la photo « {photo.name} »")

    def set_special_image(self, key: str, source: Path | None) -> None:
        """Choisit le logo (``logo``) ou l'avatar (``photo_ronde``) de la couverture.

        L'image est copiée dans le dossier de la couverture (hors ``photos/``, pour
        ne pas apparaître dans la mosaïque). ``None`` retire l'image.
        """
        if source is None:
            self._extra.pop(key, None)
            return
        source = Path(source)
        dest = self.folder / f"{key}{source.suffix.lower()}"
        if source.resolve() != dest.resolve():
            shutil.copy2(source, dest)
        self._extra[key] = dest.name

    def problems(self) -> list[str]:
        """Ce qui empêcherait de générer cette page (liste vide = tout va bien)."""
        issues = []
        if not self.values.get("titre", "").strip():
            issues.append("le titre est vide" if self.is_cover else "l'accroche est vide")
        if not self.is_cover and not self.photos():
            issues.append("aucune photo")
        return issues


# --------------------------------------------------------------------------- #
# Le journal
# --------------------------------------------------------------------------- #
class Journal:
    """Un journal = un dossier contenant une couverture et des activités."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.pages: list[Page] = []
        self.reload()

    # -- Ouverture / création ----------------------------------------------- #
    @staticmethod
    def is_journal(folder: Path) -> bool:
        """Vrai si ``folder`` contient au moins une page (activité ou couverture)."""
        folder = Path(folder)
        if not folder.is_dir():
            return False
        return any(
            (d / ACTIVITY_FILE).is_file() or (d / COVER_FILE).is_file()
            for d in folder.iterdir() if d.is_dir() and not d.name.startswith(".")
        )

    @classmethod
    def create(cls, root: Path) -> Journal:
        """Crée un journal dans ``root`` : une couverture et une première activité."""
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        journal = cls(root)
        if journal.cover is None:
            journal.add_cover()
        if not journal.activities:
            journal.add_activity("")
        return journal

    def reload(self) -> None:
        """Relit les pages depuis le disque (couverture d'abord, puis par nom)."""
        pages = []
        folders = sorted(self.root.iterdir(), key=lambda d: cle_naturelle(d.name)) \
            if self.root.is_dir() else []
        for d in folders:
            if d.is_dir() and not d.name.startswith(".") and (
                (d / ACTIVITY_FILE).is_file() or (d / COVER_FILE).is_file()
            ):
                pages.append(Page.load(d))
        covers = [p for p in pages if p.is_cover]
        self.pages = covers[:1] + [p for p in pages if not p.is_cover]

    def normaliser_noms(self) -> bool:
        """Renomme les dossiers d'activités en « Activité 1 », « Activité 2 »…

        Utile pour un journal créé avec une ancienne version (dossiers nommés
        d'après l'accroche). L'ordre des pages ne change pas. Renvoie faux, sans
        rien modifier, si un fichier ouvert empêche le renommage.
        """
        try:
            self._renumber()
            return True
        except FichierOccupe:
            return False

    @property
    def cover(self) -> Page | None:
        return self.pages[0] if self.pages and self.pages[0].is_cover else None

    @property
    def activities(self) -> list[Page]:
        return [p for p in self.pages if not p.is_cover]

    @property
    def trash(self) -> Path:
        return self.root / TRASH_DIR

    @property
    def pdf_path(self) -> Path:
        return self.root / PDF_NAME

    # -- Pages --------------------------------------------------------------- #
    def add_cover(self) -> Page:
        """Ajoute la page de couverture (une seule par journal)."""
        if self.cover is not None:
            return self.cover
        page = Page(self.root / COVER_FOLDER, is_cover=True,
                    values={"titre": "JOURNAL DE CLASSE"})
        page.save()
        page.photos_dir.mkdir(exist_ok=True)
        self.pages.insert(0, page)
        return page

    def add_activity(self, title: str = "") -> Page:
        """Ajoute une activité à la fin du journal."""
        number = len(self.activities) + 1
        folder = _unique_path(self.root / ACTIVITY_FOLDER.format(n=number))
        page = Page(folder, is_cover=False, values={"titre": title})
        page.save()
        page.photos_dir.mkdir(exist_ok=True)
        self.pages.append(page)
        return page

    def remove_page(self, page: Page) -> Path:
        """Retire une page (son dossier part dans la corbeille, récupérable)."""
        self.trash.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = _unique_path(self.trash / f"{stamp}_{page.folder.name}")
        deplacer(page.folder, dest, f"supprimer la page « {page.label} »")
        self.pages.remove(page)
        # Les pages suivantes sont renumérotées ; si un fichier ouvert l'empêche, la
        # page est bien supprimée et la numérotation sera refaite à la prochaine
        # ouverture du journal (l'ordre, lui, reste juste).
        with contextlib.suppress(FichierOccupe):
            self._renumber()
        return dest

    def move(self, page: Page, delta: int) -> None:
        """Déplace une activité de ``delta`` rangs (-1 : vers le haut)."""
        if page.is_cover:
            return  # la couverture reste toujours en premier
        acts = self.activities
        i = acts.index(page)
        j = max(0, min(len(acts) - 1, i + delta))
        if i == j:
            return
        previous = list(self.pages)
        acts.insert(j, acts.pop(i))
        self.pages = ([self.cover] if self.cover else []) + acts
        try:
            self._renumber()
        except FichierOccupe:
            self.pages = previous  # les dossiers n'ont pas bougé : l'ordre non plus
            raise

    def _renumber(self) -> None:
        """Renomme les dossiers d'activités « Activité 1 », « Activité 2 »… dans l'ordre.

        En deux temps (noms provisoires puis définitifs) pour qu'un dossier n'en
        écrase jamais un autre. **Tout ou rien** : si un dossier ne peut pas être
        renommé (fichier ouvert), tous les renommages déjà faits sont annulés et
        :class:`~journal.fichiers.FichierOccupe` est levée.
        """
        acts = self.activities
        targets = [self.root / ACTIVITY_FOLDER.format(n=n) for n in range(1, len(acts) + 1)]
        todo = [(page, target) for page, target in zip(acts, targets) if page.folder != target]
        if not todo:
            return
        done: list[tuple[Path, Path]] = []  # (avant, après) pour pouvoir annuler
        try:
            temps = []
            for k, (page, _target) in enumerate(todo):
                tmp = _unique_path(self.root / f".renommage_{k}")
                deplacer(page.folder, tmp, "réordonner les pages")
                done.append((page.folder, tmp))
                temps.append(tmp)
            for (page, target), tmp in zip(todo, temps):
                deplacer(tmp, target, "réordonner les pages")
                done.append((tmp, target))
        except FichierOccupe:
            for before, after in reversed(done):  # annule, dans l'ordre inverse
                os.rename(after, before)
            raise
        for page, target in todo:
            page.folder = target

    # -- Vérification et génération ----------------------------------------- #
    def problems(self) -> list[tuple[Page, str]]:
        """Liste des problèmes bloquants (page concernée, explication)."""
        issues = [(page, msg) for page in self.pages for msg in page.problems()]
        if not self.activities:
            issues.append((self.cover, "le journal ne contient aucune activité"))
        return issues

    def save_all(self) -> None:
        for page in self.pages:
            page.save()

    def generate(self, progress: Callable[[str], None] | None = None) -> Path:
        """Enregistre tout puis génère ``journal.pdf`` et ``journal.pptx``."""
        from journal import resources
        from journal.cli import run

        self.save_all()
        # Avant de travailler : le PDF ou le PowerPoint précédent est-il ouvert ?
        verifier_libres([self.pdf_path, self.pdf_path.with_suffix(".pptx")],
                        "enregistrer le journal")
        return run(
            paths=[self.root],
            out_path=self.pdf_path,
            config_dir=resources.config_dir(),
            progress=progress,
        )


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
def _by_date(photos: list[Path]) -> list[Path]:
    """Trie des photos comme le journal : date EXIF, sinon date du fichier, puis nom."""
    from PIL import Image

    from journal.imaging.analyze import exif_date

    def key(path: Path) -> tuple[datetime, str]:
        when = None
        try:
            with Image.open(path) as img:  # lit l'en-tête seulement, pas l'image
                when = exif_date(img)
        except Exception:
            pass
        if when is None:
            try:
                when = datetime.fromtimestamp(path.stat().st_mtime)
            except OSError:
                when = datetime.max
        return when, path.name.lower()

    return sorted(photos, key=key)


def _unique_path(path: Path) -> Path:
    """``path`` s'il est libre, sinon ``nom (2).ext``, ``nom (3).ext``…"""
    if not path.exists():
        return path
    for n in range(2, 10_000):
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(path)


def _toml_string(value: str) -> str:
    """Chaîne TOML : JSON produit exactement les échappements admis par TOML."""
    return json.dumps(value, ensure_ascii=False)


def _toml_value(value) -> str:
    """Valeur TOML simple (texte, nombre, booléen, liste)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return _toml_string(str(value))

