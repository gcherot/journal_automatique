"""Gestion d'un journal sans manipuler les dossiers à la main.

C'est la « logique » de l'application graphique (:mod:`journal.gui`) : créer un
journal, ajouter / supprimer / réordonner des pages, saisir les textes, ajouter
des photos. Tout reste enregistré dans la **même organisation de dossiers** que
celle lue par le générateur, si bien qu'un journal créé avec l'application peut
aussi être produit par les lanceurs ou la ligne de commande, et inversement :

    Mon journal/
    ├── 00_couverture/     couverture.toml + photos/ (+ logo, photo ronde)
    ├── Activité 01/       activite.toml + photos/
    ├── Activité 02/       activite.toml + photos/
    ├── .corbeille/        pages et photos retirées (récupérables)
    ├── journal.pdf        ← généré
    └── journal.pptx       ← généré

Les dossiers d'activités s'appellent « Activité 01 », « Activité 02 »… : l'ordre
des pages du journal est celui de ces numéros (jamais la date des photos).
Réordonner les pages renomme donc les dossiers. À l'intérieur d'une page, les
photos sont rangées par date de prise de vue.

À l'ouverture, :meth:`Journal.ranger_dossiers` remet de l'ordre si besoin : journal
créé avec la version 1.0 (dossiers « 01_lecture »…), ou dossiers renommés à la main.

Rien n'est jamais effacé : une page ou une photo retirée part dans ``.corbeille``.
Les photos ajoutées sont **copiées** (l'original reste en place) en conservant
leur date, ce qui préserve l'ordre chronologique.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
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
    occupe,
    verifier_libres,
)
from journal.loader import ACTIVITY_FILE, COVER_FILE, SUPPORTED_IMAGE_SUFFIXES

#: Sous-dossier des photos d'une page.
PHOTOS_DIR = "photos"
#: Dossier (caché) où partent les pages et photos retirées.
TRASH_DIR = ".corbeille"
#: Nom du dossier de couverture.
COVER_FOLDER = "00_couverture"
#: Nom des dossiers d'activités : « Activité 01 », « Activité 02 »…
ACTIVITY_FOLDER = "Activité {n:02d}"
#: Nom d'un dossier d'activité au format actuel (numéro sur deux chiffres ou plus).
_ACTIVITY_RE = re.compile(r"^Activité (\d{2,})$")
#: Nom d'un dossier d'activité créé par la version 1.0 (« 01_lecture »…).
_V1_RE = re.compile(r"^(\d+)_")
#: Préfixe des noms provisoires utilisés pendant un renommage.
_TEMP_PREFIX = ".renommage_"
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
# Remise en ordre des dossiers à l'ouverture
# --------------------------------------------------------------------------- #
@dataclass
class Rangement:
    """Ce que :meth:`Journal.ranger_dossiers` a constaté et fait.

    Attributes:
        renommages: ``(ancien nom, nouveau nom)`` des dossiers renommés.
        ancien_format: Journal créé avec la version 1.0 (« 01_lecture »…).
        manuels: Dossiers renommés ou créés à la main (nom non reconnu, ou numéro
            en double), avec leur accroche.
        trous: Vrai si des numéros « Activité NN » manquaient.
        a_la_fin: ``(ancien nom, nouveau nom, n° de page)`` des dossiers au nom non
            reconnu, placés à la fin du journal.
        ignores: Dossiers contenant des photos mais qui ne sont pas des pages
            (créés à la main, sans fichier ``activite.toml``) : laissés tels quels.
        erreur: Fichier ouvert qui a empêché la remise en ordre (rien n'a changé).
    """

    renommages: list[tuple[str, str]] = field(default_factory=list)
    ancien_format: bool = False
    manuels: list[tuple[str, str]] = field(default_factory=list)
    trous: bool = False
    a_la_fin: list[tuple[str, str, int]] = field(default_factory=list)
    ignores: list[str] = field(default_factory=list)
    erreur: OSError | None = None

    @property
    def avertir(self) -> bool:
        """Vrai si des dossiers ont été modifiés à la main (fenêtre d'avertissement)."""
        return bool(self.manuels or self.trous or self.ignores)

    def message(self) -> str:
        """Texte à afficher à l'utilisatrice (vide s'il n'y a rien à dire)."""
        lignes: list[str] = []
        if self.manuels or self.trous:
            lignes.append("Certains dossiers du journal ont été renommés ou créés à la main :")
            lignes += [f"   • « {nom} »" + (f" (page « {label} »)" if label else "")
                       for nom, label in self.manuels]
            if self.trous:
                lignes.append("   • la numérotation des dossiers « Activité » n'était pas suivie")
            lignes += ["", "Il est déconseillé de renommer ou de créer les dossiers à la main. "
                       "Pour changer l'ordre des pages ou en ajouter une, utilisez les "
                       "boutons « ▲ Monter », « ▼ Descendre » et « + Activité » de "
                       "l'application."]
            if self.erreur is None:
                concernes = {nom for nom, _label in self.manuels}
                fin = {old: num for old, _new, num in self.a_la_fin}
                lignes += ["", "Les dossiers ont été remis en ordre :"]
                for old, new in self.renommages:
                    if old in fin:
                        lignes.append(f"   • « {old} » est devenu « {new} », placé à la fin "
                                      f"du journal (page {fin[old]})")
                    elif old in concernes:
                        lignes.append(f"   • « {old} » est devenu « {new} »")
                lignes.append("Les autres pages gardent leur ordre (les dossiers sont "
                              "simplement renumérotés).")
        elif self.ancien_format and self.erreur is None and self.renommages:
            lignes.append("Les dossiers des activités ont été renommés « Activité 01 », "
                          "« Activité 02 »… pour les retrouver plus facilement dans "
                          "l'Explorateur de fichiers. L'ordre des pages n'a pas changé.")
        if self.erreur is not None and (self.manuels or self.trous or self.ancien_format):
            if lignes:
                lignes.append("")
            lignes += ["Les dossiers n'ont pas pu être remis en ordre, car un fichier est "
                       "ouvert. Rien n'a été modifié ; ce sera refait à la prochaine "
                       "ouverture du journal.", "", str(self.erreur)]
        if self.ignores:
            if lignes:
                lignes.append("")
            lignes.append("Ces dossiers contiennent des photos mais ne sont pas des pages du "
                          "journal (ils ont été créés à la main) : leurs photos n'apparaissent "
                          "pas dans le journal.")
            lignes += [f"   • « {nom} »" for nom in self.ignores]
            lignes.append("Pour les ajouter : « + Activité », puis « Ajouter des photos… ».")
        return "\n".join(lignes)


def _numero(folder_name: str) -> tuple[str, int | None]:
    """Nature d'un nom de dossier d'activité : ``("actuel" | "v1" | "inconnu", numéro)``."""
    name = unicodedata.normalize("NFC", folder_name)
    m = _ACTIVITY_RE.match(name)
    if m and name == ACTIVITY_FOLDER.format(n=int(m.group(1))):
        return "actuel", int(m.group(1))
    m = _V1_RE.match(name)
    if m:
        return "v1", int(m.group(1))
    return "inconnu", None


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
        """Relit les pages depuis le disque (couverture d'abord, puis tri naturel des noms).

        Tri naturel : « Activité 100 » vient après « Activité 99 ».
        """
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

    def ranger_dossiers(self) -> Rangement:
        """Remet les dossiers d'activités en ordre « Activité 01, 02… », si besoin.

        À appeler à l'ouverture du journal dans l'application. Cas traités :

        - journal de la version 1.0 (« 01_lecture », « 02_jardinage »…) : renommé
          dans le même ordre (simple information) ;
        - dossiers renommés ou créés à la main (nom non reconnu, numéros en double
          ou manquants) : remis en ordre, les dossiers au nom non reconnu étant
          placés à la fin (avertissement) ;
        - dossiers provisoires laissés par un renommage interrompu : récupérés.

        L'ordre des dossiers reconnus suit leur numéro (puis le tri naturel). Tout ou
        rien : si un fichier ouvert bloque, rien n'est modifié et
        :attr:`Rangement.erreur` l'explique.
        """
        result = Rangement()
        self._recuperer_provisoires()
        self.reload()
        acts = self.activities
        kinds = {p.folder: _numero(p.folder.name) for p in acts}
        result.ancien_format = any(k == "v1" for k, _n in kinds.values())
        numeros = [n for k, n in kinds.values() if k == "actuel"]
        doubles = {n for n in numeros if numeros.count(n) > 1}
        for page in acts:
            kind, n = kinds[page.folder]
            if kind == "inconnu" or (kind == "actuel" and n in doubles):
                label = page.values.get("titre", "")
                result.manuels.append((page.folder.name, _court(label)))
        # Numéros manquants : seulement si tous les dossiers sont au format actuel
        # (dans un journal 1.0, les numéros sont refaits de toute façon).
        if not result.ancien_format and not result.manuels:
            result.trous = sorted(numeros) != list(range(1, len(numeros) + 1))
        result.ignores = self._dossiers_ignores()

        connus = [p for p in acts if kinds[p.folder][0] != "inconnu"]
        connus.sort(key=lambda p: (kinds[p.folder][1], cle_naturelle(p.folder.name)))
        inconnus = [p for p in acts if kinds[p.folder][0] == "inconnu"]
        order = connus + inconnus
        anciens = {id(p): p.folder.name for p in order}
        previous = list(self.pages)
        self.pages = ([self.cover] if self.cover else []) + order
        try:
            self._renumber()
        except OSError as exc:
            self.pages = previous
            result.erreur = exc
            return result
        for num, page in enumerate(order, start=1):
            old = anciens[id(page)]
            if old != page.folder.name:
                result.renommages.append((old, page.folder.name))
            if page in inconnus:
                result.a_la_fin.append((old, page.folder.name, num))
        return result

    def _recuperer_provisoires(self) -> None:
        """Rend visibles les dossiers provisoires d'un renommage interrompu.

        Ils portent un nom caché (« .renommage_0 ») : sans cela, leurs photos
        disparaîtraient du journal. Ils sont ensuite remis en ordre comme des
        dossiers renommés à la main.
        """
        if not self.root.is_dir():
            return
        for d in sorted(self.root.iterdir()):
            if d.is_dir() and d.name.startswith(_TEMP_PREFIX):
                target = _unique_path(self.root / "Activité récupérée")
                try:
                    deplacer(d, target, "récupérer une page")
                except OSError:
                    pass  # réessayé à la prochaine ouverture

    def _dossiers_ignores(self) -> list[str]:
        """Dossiers visibles contenant des photos, mais qui ne sont pas des pages."""
        ignores = []
        pages = {p.folder for p in self.pages}
        for d in sorted(self.root.iterdir(), key=lambda d: cle_naturelle(d.name)):
            if not d.is_dir() or d.name.startswith(".") or d in pages:
                continue
            try:
                has_photos = any(f.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES
                                 for f in d.rglob("*") if f.is_file())
            except OSError:
                has_photos = False
            if has_photos:
                ignores.append(d.name)
        return ignores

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

    @property
    def pptx_path(self) -> Path:
        return self.pdf_path.with_suffix(".pptx")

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
        """Ajoute une activité à la fin du journal (dossier « Activité NN » suivant)."""
        number = len(self.activities) + 1
        last = self.activities[-1].folder.name if self.activities else ""
        kind, n = _numero(last)
        if kind == "actuel" and n is not None:
            number = max(number, n + 1)  # reste après la dernière page, même si trou
        while (self.root / ACTIVITY_FOLDER.format(n=number)).exists():
            number += 1  # jamais « Activité 03 (2) »
        page = Page(self.root / ACTIVITY_FOLDER.format(n=number), is_cover=False,
                    values={"titre": title})
        page.save()
        page.photos_dir.mkdir(exist_ok=True)
        self.pages.append(page)
        return page

    def remove_page(self, page: Page) -> Path:
        """Retire une page (son dossier part dans la corbeille, récupérable).

        Tout ou rien : si un fichier ouvert empêche de déplacer la page ou de
        renuméroter les suivantes, la page est remise en place et
        :class:`~journal.fichiers.FichierOccupe` est levée.
        """
        self.trash.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = _unique_path(self.trash / f"{stamp}_{page.folder.name}")
        origin = page.folder
        deplacer(origin, dest, f"supprimer la page « {page.label} »")
        index = self.pages.index(page)
        self.pages.remove(page)
        try:
            self._renumber()
        except OSError:
            os.rename(dest, origin)  # annule : la page revient à sa place
            self.pages.insert(index, page)
            raise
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
        except OSError:
            self.pages = previous  # les dossiers n'ont pas bougé : l'ordre non plus
            raise

    def _renumber(self) -> None:
        """Renomme les dossiers d'activités « Activité 01 », « Activité 02 »… dans l'ordre.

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
                tmp = _unique_path(self.root / f"{_TEMP_PREFIX}{k}")
                deplacer(page.folder, tmp, "réordonner les pages")
                done.append((page.folder, tmp))
                temps.append(tmp)
            for (_page, target), tmp in zip(todo, temps):
                if target.exists():  # dossier étranger au journal portant ce nom
                    raise FichierOccupe("réordonner les pages", [], [], message=(
                        f"Impossible de réordonner les pages : un dossier « {target.name} » "
                        "qui n'est pas une page du journal porte déjà ce nom. Renommez-le "
                        "ou sortez-le du dossier du journal, puis réessayez. Rien n'a été "
                        "modifié."))
                deplacer(tmp, target, "réordonner les pages")
                done.append((tmp, target))
        except OSError:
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
        """Enregistre tout puis génère ``journal.pdf`` et ``journal.pptx``.

        Raises:
            FichierOccupe: Le PDF ou le PowerPoint précédent est ouvert dans un autre
                programme (vérifié **avant** de commencer, puis à l'écriture).
        """
        from journal import resources
        from journal.cli import run

        self.save_all()
        outputs = [self.pdf_path, self.pptx_path]
        verifier_libres(outputs, "enregistrer le journal")
        try:
            return run(
                paths=[self.root],
                out_path=self.pdf_path,
                config_dir=resources.config_dir(),
                progress=progress,
            )
        except PermissionError as exc:
            raise occupe("enregistrer le journal",
                         [p for p in outputs if p.exists()]) from exc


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


def _court(text: str, max_len: int = 40) -> str:
    """Début d'un texte, pour l'afficher dans un message."""
    text = " ".join(text.split())
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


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

