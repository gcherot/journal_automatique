"""Opérations sur les fichiers du journal, sûres même quand des fichiers sont ouverts.

Sous Windows, un fichier ouvert dans un autre programme (PDF dans le lecteur,
PowerPoint, photo dans la visionneuse) ne peut être ni remplacé ni déplacé. Avant,
un déplacement raté était « rattrapé » par une copie, puis l'effacement de
l'original échouait : on se retrouvait avec **deux exemplaires**. Désormais :

- un déplacement ou un renommage réussit entièrement, ou ne change rien ;
- en cas d'échec, l'erreur :class:`FichierOccupe` dit **quels fichiers** sont
  ouverts et **dans quel programme** (Windows), pour que l'utilisatrice les ferme.

Le nom des programmes est obtenu par le « Gestionnaire de redémarrage » de Windows
(Restart Manager), l'outil qu'utilisent les installateurs pour dire « fermez tel
programme ». Sur Mac et Linux, ou s'il ne répond pas, on donne seulement les fichiers.
"""

from __future__ import annotations

import filecmp
import os
import re
import sys
from pathlib import Path


class FichierOccupe(OSError):
    """Une opération est impossible car des fichiers sont ouverts ailleurs."""

    def __init__(self, action: str, paths: list[Path], programmes: list[str]) -> None:
        self.paths = paths
        self.programmes = programmes
        lignes = [f"Impossible de {action} : un fichier est ouvert dans un autre programme."]
        if programmes:
            lignes.append("Programme(s) à fermer : " + ", ".join(programmes) + ".")
        if paths:
            noms = [p.name for p in paths[:5]] + (["…"] if len(paths) > 5 else [])
            lignes.append("Fichier(s) concerné(s) : " + ", ".join(noms))
        lignes.append("Fermez-le(s), puis réessayez. Rien n'a été modifié.")
        super().__init__("\n".join(lignes))


# --------------------------------------------------------------------------- #
# Qui utilise ces fichiers ? (Windows)
# --------------------------------------------------------------------------- #
def programmes_utilisant(paths: list[Path]) -> list[str]:
    """Noms des programmes qui ont ouvert l'un de ``paths`` (Windows ; sinon ``[]``)."""
    paths = [Path(p) for p in paths if Path(p).is_file()]
    if sys.platform != "win32" or not paths:
        return []
    try:
        return _restart_manager(paths)
    except Exception:  # API indisponible : on se contente de la liste des fichiers
        return []


def _restart_manager(paths: list[Path]) -> list[str]:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes

    class _UniqueProcess(ctypes.Structure):
        _fields_ = [("dwProcessId", wintypes.DWORD), ("ProcessStartTime", wintypes.FILETIME)]

    class _ProcessInfo(ctypes.Structure):
        _fields_ = [
            ("Process", _UniqueProcess),
            ("strAppName", wintypes.WCHAR * 256),
            ("strServiceShortName", wintypes.WCHAR * 64),
            ("ApplicationType", ctypes.c_int),
            ("AppStatus", wintypes.ULONG),
            ("TSSessionId", wintypes.DWORD),
            ("bRestartable", wintypes.BOOL),
        ]

    rm = ctypes.WinDLL("rstrtmgr")
    session = wintypes.DWORD()
    key = ctypes.create_unicode_buffer(64)
    if rm.RmStartSession(ctypes.byref(session), 0, key) != 0:
        return []
    try:
        names = (wintypes.LPCWSTR * len(paths))(*[str(p) for p in paths])
        if rm.RmRegisterResources(session, len(paths), names, 0, None, 0, None) != 0:
            return []
        needed, count, reasons = wintypes.UINT(0), wintypes.UINT(0), wintypes.DWORD()
        rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), None,
                     ctypes.byref(reasons))
        if needed.value == 0:
            return []
        infos = (_ProcessInfo * needed.value)()
        count.value = needed.value
        if rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), infos,
                        ctypes.byref(reasons)) != 0:
            return []
        seen: list[str] = []
        for info in infos[: count.value]:
            name = info.strAppName.strip()
            if name and name not in seen:
                seen.append(name)
        return seen
    finally:
        rm.RmEndSession(session)


def _fichiers_de(path: Path) -> list[Path]:
    """Le fichier lui-même, ou tous les fichiers d'un dossier (sous-dossiers compris)."""
    path = Path(path)
    if path.is_dir():
        return [p for p in path.rglob("*") if p.is_file()]
    return [path] if path.exists() else []


# --------------------------------------------------------------------------- #
# Vérifications et déplacements « tout ou rien »
# --------------------------------------------------------------------------- #
def est_libre(path: Path) -> bool:
    """Vrai si ``path`` peut être remplacé (fichier absent, ou pas ouvert ailleurs)."""
    path = Path(path)
    if not path.exists():
        return True
    try:
        # Ouvrir en écriture sans rien modifier : échoue si un programme le verrouille.
        with open(path, "r+b"):
            pass
        return True
    except PermissionError:
        return False
    except OSError:
        return True


def verifier_libres(paths: list[Path], action: str) -> None:
    """Lève :class:`FichierOccupe` si l'un des fichiers ``paths`` est ouvert ailleurs."""
    occupes = [Path(p) for p in paths if not est_libre(p)]
    if occupes:
        raise FichierOccupe(action, occupes, programmes_utilisant(occupes))


def deplacer(src: Path, dest: Path, action: str) -> Path:
    """Déplace / renomme ``src`` en ``dest`` (même disque) **sans jamais copier**.

    Contrairement à ``shutil.move``, ne se replie pas sur « copier puis effacer »
    (source des doublons) : soit le déplacement réussit, soit rien ne change et
    :class:`FichierOccupe` explique quel fichier bloque.
    """
    src, dest = Path(src), Path(dest)
    try:
        os.rename(src, dest)
        return dest
    except PermissionError as exc:
        fichiers = _fichiers_de(src)
        occupes = [p for p in fichiers if not est_libre(p)] or fichiers[:5]
        raise FichierOccupe(action, occupes, programmes_utilisant(fichiers)) from exc


def meme_contenu(a: Path, b: Path) -> bool:
    """Vrai si deux fichiers ont exactement le même contenu."""
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def cle_naturelle(nom: str) -> list:
    """Clé de tri « naturel » : « Activité 2 » avant « Activité 10 »."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", nom)]
