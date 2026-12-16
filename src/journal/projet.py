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
#: Nom approché, une fois accents et majuscules retirés : « Activité 1 »,
#: « activite 3 », « Activite_12 »… (dossier renommé à la main).
_APPROX_RE = re.compile(r"^activite[\s_-]*(\d+)$")
#: Nom d'un dossier d'activité créé par la version 1.0 (« 01_lecture »…).
_V1_RE = re.compile(r"^(\d+)_")
#: Préfixe des noms provisoires utilisés pendant un renommage.
_TEMP_PREFIX = ".renommage_"
#: Nom donné à un dossier provisoire récupéré (placé à la fin du journal).
_RECOVERED = "Activité récupérée"
#: Suffixe ajouté à un dossier qui n'est pas une page mais porte le nom d'une page.
_NOT_A_PAGE = " (pas une page)"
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
        if not self.folder.is_dir():
            # Jamais recréé : la page a été déplacée (mise de côté, corbeille) et un
            # dossier neuf ferait une page en double.
            raise PageIntrouvable(
                f"Impossible d'enregistrer la page « {self.label} » : son dossier "
                f"« {self.folder.name} » n'existe plus (déplacé ou renommé). Rien n'a été "
                "créé. Rouvrez le journal pour retrouver ses pages.")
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
        if not self.folder.is_dir():
            return [f"son dossier « {self.folder.name} » est introuvable (renommé ou "
                    "déplacé à la main ?) : rouvrez le journal"]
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
        manuels: Dossiers renommés ou créés à la main (nom non reconnu ou approché,
            ou numéro en double), avec leur accroche.
        doubles: Parmi ``manuels``, les dossiers dont le numéro est en double.
        trous: Vrai si des numéros « Activité NN » manquaient.
        a_la_fin: ``(ancien nom, nouveau nom, n° de page)`` des dossiers au nom non
            reconnu, placés à la fin du journal.
        recuperes: ``(accroche, nom du dossier)`` des pages retrouvées dans un dossier
            provisoire (renommage interrompu), placées à la fin du journal.
        provisoires_restants: Dossiers provisoires qui n'ont pas pu être récupérés
            (fichier ouvert) : la génération est bloquée tant qu'il en reste.
        mis_a_part: ``(ancien nom, nouveau nom)`` des dossiers qui ne sont pas des
            pages mais portaient le nom d'une page : renommés, rien n'est effacé.
        ignores: Dossiers contenant des photos mais qui ne sont pas des pages
            (créés à la main, sans fichier ``activite.toml``) : laissés tels quels.
        erreur: Ce qui a empêché la remise en ordre (rien n'a changé).
    """

    renommages: list[tuple[str, str]] = field(default_factory=list)
    ancien_format: bool = False
    manuels: list[tuple[str, str]] = field(default_factory=list)
    doubles: list[str] = field(default_factory=list)
    trous: bool = False
    a_la_fin: list[tuple[str, str, int]] = field(default_factory=list)
    recuperes: list[tuple[str, str]] = field(default_factory=list)
    provisoires_restants: list[str] = field(default_factory=list)
    mis_a_part: list[tuple[str, str]] = field(default_factory=list)
    ignores: list[str] = field(default_factory=list)
    erreur: OSError | None = None

    @property
    def avertir(self) -> bool:
        """Vrai s'il faut une fenêtre d'avertissement (et non une simple information)."""
        return bool(self.manuels or self.trous or self.ignores or self.recuperes
                    or self.provisoires_restants or self.mis_a_part or self.erreur)

    def message(self) -> str:
        """Texte à afficher à l'utilisatrice (vide s'il n'y a rien à dire)."""
        parties = [self._msg_recuperes(), self._msg_manuels(), self._msg_mis_a_part(),
                   self._msg_erreur(), self._msg_ignores()]
        return "\n\n".join(p for p in parties if p)

    def _msg_recuperes(self) -> str:
        lignes: list[str] = []
        if self.recuperes:
            lignes.append("Un changement de l'ordre des pages avait été interrompu (fichier "
                          "ouvert, ordinateur éteint…). Les pages concernées ont été "
                          "retrouvées et placées à la fin du journal :")
            lignes += _liste([f"page « {label or 'sans accroche'} » (dossier « {nom} »)"
                              for label, nom in self.recuperes])
            lignes.append("Aucune photo n'a été perdue. Vérifiez leur place et déplacez-les "
                          "avec « ▲ Monter » / « ▼ Descendre » si besoin.")
        if self.provisoires_restants:
            if lignes:
                lignes.append("")
            n = len(self.provisoires_restants)
            quoi = "Une page est encore mise" if n == 1 else f"{n} pages sont encore mises"
            lignes.append(f"{quoi} de côté dans un dossier caché, car "
                          "une photo ou un dossier est toujours ouvert. Aucune photo n'est "
                          "perdue.")
            lignes.append(_A_FAIRE)
        return "\n".join(lignes)

    def _msg_manuels(self) -> str:
        conseil = ("Il est déconseillé de renommer ou de créer les dossiers à la main : "
                   "utilisez plutôt les boutons « ▲ Monter », « ▼ Descendre » et "
                   "« + Activité » de l'application.")
        lignes: list[str] = []
        if self.manuels:
            # Une seule liste : chaque dossier et ce qu'il est devenu.
            nouveaux = dict(self.renommages) if self.erreur is None else {}
            fin = {old: num for old, _new, num in self.a_la_fin}
            lignes.append("Certains dossiers du journal ont été renommés ou créés à la main"
                          + (" ; ils ont été remis en ordre :" if nouveaux else " :"))
            items = []
            for nom, label in self.manuels:
                item = f"« {nom} »" + (f" (page « {label} »)" if label else "")
                if nom in self.doubles:
                    item += ", numéro en double"
                if nom in nouveaux:
                    item += f" → « {nouveaux[nom]} »"
                if nom in fin:
                    item += f", placé à la fin (page {fin[nom]})"
                items.append(item)
            lignes += _liste(items)
            if self.trous:
                lignes.append("   • la numérotation des dossiers « Activité » n'était pas suivie")
            if self.erreur is None:
                lignes.append("Les autres pages gardent leur ordre.")
            lignes.append(conseil)
        elif self.trous:
            lignes.append("La numérotation des dossiers « Activité » n'était pas suivie "
                          "(un dossier a sans doute été supprimé ou renommé à la main).")
            if self.erreur is None and self.renommages:
                lignes.append("Ils ont été renumérotés, sans changer l'ordre des pages :")
                lignes += _liste([f"« {old} » est devenu « {new} »"
                                  for old, new in self.renommages])
            lignes.append(conseil)
        elif self.ancien_format and self.erreur is None and self.renommages:
            lignes.append("Les dossiers des activités ont été renommés « Activité 01 », "
                          "« Activité 02 »… pour les retrouver plus facilement dans "
                          "l'Explorateur de fichiers. L'ordre des pages n'a pas changé.")
        return "\n".join(lignes)

    def _msg_mis_a_part(self) -> str:
        if not self.mis_a_part:
            return ""
        lignes = ["Ces dossiers portaient le nom d'une page sans en être une (pas de "
                  "fichier « activite.toml ») : ils ont été renommés pour laisser la place "
                  "aux pages. Rien n'a été effacé."]
        lignes += _liste([f"« {old} » → « {new} »" for old, new in self.mis_a_part])
        return "\n".join(lignes)

    def _msg_erreur(self) -> str:
        if self.erreur is None:
            return ""
        return ("Les dossiers n'ont pas pu être remis en ordre. Rien n'a été modifié ; "
                "ce sera refait à la prochaine ouverture du journal. Raison :\n\n"
                + str(self.erreur))

    def _msg_ignores(self) -> str:
        if not self.ignores:
            return ""
        lignes = ["Ces dossiers contiennent des photos mais ne sont pas des pages du "
                  "journal (ils ont été créés à la main) : leurs photos n'apparaissent "
                  "pas dans le journal."]
        lignes += _liste([f"« {nom} »" for nom in self.ignores])
        lignes.append("Pour les ajouter : « + Activité », puis « Ajouter des photos… ». "
                      "Une fois les photos placées dans une activité, vous pouvez supprimer "
                      "ce dossier : ce message ne s'affichera plus.")
        return "\n".join(lignes)


def _numero(folder_name: str) -> tuple[str, int | None]:
    """Nature d'un nom de dossier d'activité, et son numéro.

    - ``"actuel"`` : exactement « Activité 01 », « Activité 12 »… ;
    - ``"approche"`` : renommé à la main mais compréhensible (« Activité 1 »,
      « activite 3 », « Activite 12 ») : rangé à son numéro, puis renommé ;
    - ``"v1"`` : version 1.0 (« 01_lecture ») ;
    - ``"inconnu"`` : pas de numéro reconnu (placé à la fin du journal).
    """
    name = unicodedata.normalize("NFC", folder_name)
    m = _ACTIVITY_RE.match(name)
    if m and name == ACTIVITY_FOLDER.format(n=int(m.group(1))):
        return "actuel", int(m.group(1))
    m = _APPROX_RE.match(_sans_accents(name).strip())
    if m:
        return "approche", int(m.group(1))
    m = _V1_RE.match(name)
    if m:
        return "v1", int(m.group(1))
    return "inconnu", None


def _sans_accents(text: str) -> str:
    """Minuscules sans accents : « Activité » → « activite »."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


# --------------------------------------------------------------------------- #
# Le journal
# --------------------------------------------------------------------------- #
class Journal:
    """Un journal = un dossier contenant une couverture et des activités."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.pages: list[Page] = []
        #: Dossiers étrangers renommés par le dernier renumérotage (voir _renumber).
        self.mis_a_part: list[tuple[str, str]] = []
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
        - dossiers renommés ou créés à la main : un nom compréhensible (« Activité 1 »,
          « activite 3 ») garde sa place ; un nom non reconnu va à la fin ; numéros en
          double ou manquants : remis en ordre (avertissement) ;
        - dossiers provisoires laissés par un renommage interrompu : récupérés, placés
          à la fin, avec un message qui le dit ;
        - dossier qui n'est pas une page mais porte le nom d'une page : renommé
          « … (pas une page) » pour libérer le nom (rien n'est effacé).

        L'ordre des dossiers reconnus suit leur numéro (puis le tri naturel du nom).
        Tout ou rien : si un fichier ouvert bloque, rien n'est modifié et
        :attr:`Rangement.erreur` l'explique.
        """
        result = Rangement()
        recuperes = self._recuperer_provisoires()
        result.provisoires_restants = [d.name for d in self.provisoires()]
        self.reload()
        acts = self.activities
        recup = [p for p in acts if p.folder in recuperes]
        if result.provisoires_restants:
            # Des pages sont encore cachées : surtout ne rien renuméroter (cela
            # bloquerait à nouveau et cacherait d'autres pages). On attend.
            result.recuperes = [(_court(p.values.get("titre", "")), p.folder.name)
                                for p in recup]
            return result
        kinds = {p.folder: _numero(p.folder.name) for p in acts}
        result.ancien_format = any(k == "v1" for k, _n in kinds.values())
        numeros = [n for k, n in kinds.values() if k in ("actuel", "approche")]
        doubles = {n for n in numeros if numeros.count(n) > 1}
        for page in acts:
            kind, n = kinds[page.folder]
            if page in recup:
                continue  # message spécifique, ce n'est pas un renommage à la main
            double = kind in ("actuel", "approche") and n in doubles
            if kind in ("inconnu", "approche") or double:
                label = page.values.get("titre", "")
                result.manuels.append((page.folder.name, _court(label)))
                if double:
                    result.doubles.append(page.folder.name)
        # Numéros manquants : seulement si tous les dossiers sont au format actuel
        # (dans un journal 1.0, les numéros sont refaits de toute façon ; après une
        # récupération, les trous viennent de l'incident, déjà expliqué).
        if not result.ancien_format and not result.manuels and not recup:
            result.trous = sorted(numeros) != list(range(1, len(numeros) + 1))

        # Ordre : numéros reconnus (tri naturel du nom complet en cas de doublon),
        # puis noms non reconnus, puis pages récupérées.
        connus = [p for p in acts if kinds[p.folder][0] != "inconnu"]
        connus.sort(key=lambda p: (kinds[p.folder][1], cle_naturelle(p.folder.name)))
        inconnus = [p for p in acts if kinds[p.folder][0] == "inconnu" and p not in recup]
        order = connus + inconnus + recup
        anciens = {id(p): p.folder.name for p in order}
        previous = list(self.pages)
        self.pages = ([self.cover] if self.cover else []) + order
        try:
            self._renumber()
        except OSError as exc:
            self.pages = previous
            result.erreur = exc
        else:
            result.mis_a_part = list(self.mis_a_part)
            for num, page in enumerate(order, start=1):
                old = anciens[id(page)]
                if old != page.folder.name:
                    result.renommages.append((old, page.folder.name))
                if page in inconnus:
                    result.a_la_fin.append((old, page.folder.name, num))
        result.recuperes = [(_court(p.values.get("titre", "")), p.folder.name) for p in recup]
        result.ignores = self._dossiers_ignores()
        return result

    def provisoires(self) -> list[Path]:
        """Dossiers provisoires (cachés) laissés par un renommage interrompu.

        Tant qu'il en reste, les pages qu'ils contiennent manqueraient au journal :
        la génération est refusée (voir :meth:`problems`).
        """
        if not self.root.is_dir():
            return []
        return sorted((d for d in self.root.iterdir()
                       if d.is_dir() and d.name.startswith(_TEMP_PREFIX)),
                      key=lambda d: cle_naturelle(d.name))

    def _recuperer_provisoires(self) -> list[Path]:
        """Rend visibles les dossiers provisoires d'un renommage interrompu.

        Ils portent un nom caché (« .renommage_0 ») : sans cela, leurs photos
        disparaîtraient du journal. Ils sont renommés « Activité récupérée » puis
        placés à la fin du journal par :meth:`ranger_dossiers`.

        Returns:
            Les nouveaux chemins des dossiers récupérés.
        """
        recuperes = []
        for d in self.provisoires():
            target = _unique_path(self.root / _RECOVERED)
            try:
                recuperes.append(deplacer(d, target, "récupérer une page"))
            except OSError:
                pass  # signalé par Rangement.provisoires_restants ; réessayé plus tard
        return recuperes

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
        page.folder.mkdir(parents=True, exist_ok=True)
        page.save()
        page.photos_dir.mkdir(exist_ok=True)
        self.pages.insert(0, page)
        return page

    def _verifier_rien_de_cote(self) -> None:
        """Refuse de réorganiser tant que des pages sont mises de côté (provisoires)."""
        if self.provisoires():
            raise PagesMisesDeCote("Action impossible pour l'instant : " + _PROVISOIRES)

    def add_activity(self, title: str = "") -> Page:
        """Ajoute une activité à la fin du journal (dossier « Activité NN » suivant)."""
        self._verifier_rien_de_cote()
        number = len(self.activities) + 1
        last = self.activities[-1].folder.name if self.activities else ""
        kind, n = _numero(last)
        if kind == "actuel" and n is not None:
            number = max(number, n + 1)  # reste après la dernière page, même si trou
        while (self.root / ACTIVITY_FOLDER.format(n=number)).exists():
            number += 1  # jamais « Activité 03 (2) »
        page = Page(self.root / ACTIVITY_FOLDER.format(n=number), is_cover=False,
                    values={"titre": title})
        page.folder.mkdir(parents=True, exist_ok=True)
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
        self._verifier_rien_de_cote()
        self.trash.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = _unique_path(self.trash / f"{stamp}_{page.folder.name}")
        origin = page.folder
        deplacer(origin, dest, f"supprimer la page « {page.label} »")
        index = self.pages.index(page)
        self.pages.remove(page)
        try:
            self._renumber()
        except RenommageInterrompu:
            raise  # la page reste dans la corbeille, comme demandé ; voir l'erreur
        except OSError as exc:
            try:
                os.rename(dest, origin)  # annule : la page revient à sa place
            except OSError:
                # Rare : la page est bien dans la corbeille (c'était la demande), mais
                # les suivantes n'ont pas été renumérotées. Rien n'est perdu.
                raise RenommageInterrompu(
                    f"La page « {page.label} » a bien été placée dans la corbeille, mais "
                    "les dossiers des pages suivantes n'ont pas pu être renumérotés :\n\n"
                    f"{exc}\n\nAucune page n'est perdue. Ils seront renumérotés à la "
                    "prochaine ouverture du journal.") from exc
            self.pages.insert(index, page)
            raise
        return dest

    def move(self, page: Page, delta: int) -> None:
        """Déplace une activité de ``delta`` rangs (-1 : vers le haut)."""
        if page.is_cover:
            return  # la couverture reste toujours en premier
        self._verifier_rien_de_cote()
        acts = self.activities
        if page not in acts:  # page d'une ancienne lecture du disque
            raise PageIntrouvable(f"Impossible de déplacer la page « {page.label} » : elle "
                                  "n'est plus dans le journal (dossier renommé ou déplacé "
                                  "à la main ?). Le journal va être relu.")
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
        écrase jamais un autre. Un dossier qui n'est pas une page mais porte un nom
        visé (« Activité 02 » créé à la main, sans ``activite.toml``) est d'abord
        renommé « Activité 02 (pas une page) » : rien n'est effacé, et il ne bloque
        plus les pages (voir :attr:`mis_a_part`).

        **Tout ou rien** : si un dossier ne peut pas être renommé (fichier ouvert),
        tous les renommages déjà faits sont annulés et l'erreur est relevée
        (:class:`~journal.fichiers.FichierOccupe` en général). Si l'annulation
        elle-même échoue, :class:`RenommageInterrompu` est levée : des pages peuvent
        alors rester dans un dossier provisoire, récupéré par :meth:`ranger_dossiers`.
        """
        self.mis_a_part = []
        acts = self.activities
        targets = [self.root / ACTIVITY_FOLDER.format(n=n) for n in range(1, len(acts) + 1)]
        todo = [(page, target) for page, target in zip(acts, targets) if page.folder != target]
        if not todo:
            return
        done: list[tuple[Path, Path]] = []  # (avant, après) pour pouvoir annuler
        mis_a_part: list[tuple[str, str]] = []
        try:
            for _page, target in todo:
                if target.exists() and not any(_meme(target, p.folder) for p in self.pages):
                    aside = _unique_path(target.with_name(target.name + _NOT_A_PAGE))
                    deplacer(target, aside, "réordonner les pages")
                    done.append((target, aside))
                    mis_a_part.append((target.name, aside.name))
            temps = []
            for k, (page, _target) in enumerate(todo):
                tmp = _unique_path(self.root / f"{_TEMP_PREFIX}{k}")
                deplacer(page.folder, tmp, "réordonner les pages")
                done.append((page.folder, tmp))
                temps.append(tmp)
            for (_page, target), tmp in zip(todo, temps):
                if target.exists():  # apparu entre-temps : on ne l'écrase jamais
                    raise FichierOccupe("réordonner les pages", [], [], message=(
                        f"Impossible de réordonner les pages : un dossier « {target.name} » "
                        "qui n'est pas une page du journal porte déjà ce nom. Renommez-le "
                        "ou sortez-le du dossier du journal, puis réessayez. Rien n'a été "
                        "modifié."))
                deplacer(tmp, target, "réordonner les pages")
                done.append((tmp, target))
        except OSError as exc:
            echecs = []
            for before, after in reversed(done):  # annule, dans l'ordre inverse
                try:
                    os.rename(after, before)
                except OSError:
                    echecs.append(after.name)
            if echecs:
                # Cause sans sa consigne « réessayez / rien n'a été modifié », plus juste ici.
                cause = "\n".join(line for line in str(exc).splitlines()
                                  if not line.startswith("Fermez-le(s)"))
                raise RenommageInterrompu(
                    f"{cause}\n\nCertaines pages n'ont pas pu reprendre leur place : elles "
                    "sont mises de côté dans un dossier caché. Aucune photo n'est perdue.\n"
                    "Fermez les photos et les dossiers ouverts, puis cliquez sur OK : "
                    "l'application remettra ces pages en place.") from exc
            raise
        for page, target in todo:
            page.folder = target
        self.mis_a_part = mis_a_part

    # -- Vérification et génération ----------------------------------------- #
    def problems(self) -> list[tuple[Page | None, str]]:
        """Liste des problèmes bloquants (page concernée, explication)."""
        issues: list[tuple[Page | None, str]] = []
        if self.provisoires():
            issues.append((None, _PROVISOIRES))
        issues += [(page, msg) for page in self.pages for msg in page.problems()]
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

        if self.provisoires():  # des pages manqueraient au journal : jamais
            raise ValueError(_PROVISOIRES)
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


class RenommageInterrompu(OSError):
    """Un renommage a échoué **et** n'a pas pu être entièrement annulé.

    Des pages peuvent être restées dans un dossier provisoire caché : il faut
    appeler :meth:`Journal.ranger_dossiers` pour les récupérer avant toute génération.
    """

    def __str__(self) -> str:
        return self.args[0]


#: Pourquoi la génération est refusée tant qu'il reste des dossiers provisoires.
_A_FAIRE = ("Fermez les photos et les dossiers ouverts : l'application remettra ces pages "
            "en place à votre prochaine action (ou rouvrez le journal avec « Ouvrir un "
            "autre journal… »). D'ici là, elles n'apparaissent pas dans la liste, et on ne "
            "peut ni générer le journal ni ajouter, déplacer ou supprimer des pages.")
#: Pourquoi la génération (ou une réorganisation) est refusée.
_PROVISOIRES = ("des pages sont mises de côté dans un dossier caché après un changement "
                "d'ordre interrompu (aucune photo n'est perdue). " + _A_FAIRE)


class PagesMisesDeCote(OSError):
    """Action refusée : des pages attendent d'être récupérées (dossiers provisoires)."""

    def __str__(self) -> str:
        return self.args[0]


class PageIntrouvable(FileNotFoundError):
    """Le dossier d'une page a disparu : on ne le recrée jamais (pas de page en double)."""

    def __str__(self) -> str:
        return self.args[0]


# --------------------------------------------------------------------------- #
# Utilitaires
# --------------------------------------------------------------------------- #
#: Nombre maximal d'éléments d'une liste dans un message : la fenêtre doit tenir
#: sur un petit écran (portable de 768 px de haut), bouton OK compris.
MAX_LISTE = 4


def _liste(items: list[str], max_items: int = MAX_LISTE) -> list[str]:
    """Lignes « • … » d'une liste, limitée à ``max_items`` (« … et N autres »)."""
    lignes = [f"   • {item}" for item in items[:max_items]]
    reste = len(items) - max_items
    if reste > 0:
        lignes.append(f"   • … et {reste} autre{'s' if reste > 1 else ''}")
    return lignes


def _meme(a: Path, b: Path) -> bool:
    """Vrai si ``a`` et ``b`` désignent le même dossier (Windows ignore la casse)."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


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

