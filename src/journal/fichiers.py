"""Opérations sur les fichiers du journal, sûres même quand des fichiers sont ouverts.

Sous Windows, un fichier ouvert dans un autre programme (PDF dans le lecteur,
PowerPoint, photo dans la visionneuse) ne peut être ni remplacé ni déplacé. Avant,
un déplacement raté était « rattrapé » par une copie, puis l'effacement de
l'original échouait : on se retrouvait avec **deux exemplaires**. Désormais :

- un déplacement ou un renommage réussit entièrement, ou ne change rien ;
- en cas d'échec, l'erreur :class:`FichierOccupe` dit **quels fichiers** sont
  ouverts et **dans quel programme** (Windows), pour que l'utilisatrice les ferme.
  Les programmes ne sont jamais fermés automatiquement.

Le nom des programmes est obtenu par le « Gestionnaire de redémarrage » de Windows
(Restart Manager), l'outil qu'utilisent les installateurs pour dire « fermez tel
programme ». Sur Mac et Linux, ou s'il ne répond pas, on donne seulement les fichiers.
"""

from __future__ import annotations

import filecmp
import os
import re
import sys
import time
from pathlib import Path

#: Au-delà, on ne cherche pas fichier par fichier qui bloque (dossier très chargé).
_MAX_FICHIERS_INSPECTES = 300
#: Nouvelles tentatives d'un déplacement refusé : l'antivirus ou la création des
#: vignettes par l'Explorateur bloquent parfois un fichier quelques instants.
_ESSAIS = 3
_PAUSE_S = 0.3


#: Initiales qui demandent l'élision de « de » (« d'enregistrer »).
_VOYELLES = set("aeiouyàâäéèêëîïôöùûü")


def de(action: str) -> str:
    """« de » élidé devant une voyelle : « d'enregistrer », « de supprimer »."""
    return "d'" + action if action[:1].lower() in _VOYELLES else "de " + action


class FichierOccupe(OSError):
    """Une opération est impossible car des fichiers sont ouverts ailleurs.

    Sert aussi quand des fichiers sont en **lecture seule** (ou que les droits
    manquent) : ``lecture_seule`` les liste, et le message le dit, au lieu de
    parler à tort d'un fichier ouvert.
    """

    def __init__(self, action: str, paths: list[Path], programmes: list[str],
                 message: str = "", lecture_seule: list[Path] | None = None) -> None:
        self.action = action
        self.paths = [Path(p) for p in paths]
        self.programmes = programmes
        self.lecture_seule = [Path(p) for p in lecture_seule or []]
        if message:  # cas particulier, expliqué par l'appelant
            super().__init__(message)
            return
        debut = f"Impossible {de(action)}"
        lignes: list[str] = []
        if self.paths:
            lignes.append(f"{debut} : un fichier est ouvert dans un autre programme.")
        elif self.lecture_seule:
            lignes.append(f"{debut} : un fichier ou un dossier est en lecture seule, ou "
                          "vous n'avez pas les droits pour le modifier.")
        else:
            lignes.append(f"{debut} : une photo ou un dossier du journal est probablement "
                          "ouvert dans un autre programme (visionneuse de photos, "
                          "Explorateur de fichiers…).")
        if programmes:
            lignes.append("Programme(s) à fermer : " + ", ".join(programmes) + ".")
        if self.paths:
            lignes.append("Fichier(s) concerné(s) : " + _noms(self.paths) + ".")
        if self.lecture_seule:
            lignes.append("En lecture seule (ou droits insuffisants) : "
                          + _noms(self.lecture_seule) + ".")
        if self.paths or not self.lecture_seule:
            lignes.append("Fermez-le(s), puis réessayez. Rien n'a été modifié.")
        if self.lecture_seule:
            lignes.append("Décochez « Lecture seule » (clic droit, puis Propriétés), ou "
                          "copiez le journal dans un dossier où vous pouvez écrire (par "
                          "exemple « Documents »), puis réessayez. Rien n'a été modifié.")
        super().__init__("\n".join(lignes))

    def __str__(self) -> str:  # le message seul, sans « [Errno …] »
        return self.args[0]


def _noms(paths: list[Path]) -> str:
    """Noms des 5 premiers fichiers, pour un message."""
    return ", ".join([p.name for p in paths[:5]] + (["…"] if len(paths) > 5 else []))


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


def fichiers_ouverts(paths: list[Path]) -> list[Path]:
    """Parmi ``paths``, ceux qui sont ouverts dans un programme (au mieux).

    Sous Windows, on interroge le Gestionnaire de redémarrage fichier par fichier ;
    partout, on essaie aussi d'ouvrir le fichier en écriture (échoue s'il est
    verrouillé).
    """
    paths = [Path(p) for p in paths]
    ouverts = [p for p in paths if not est_libre(p)]
    if sys.platform == "win32" and len(paths) <= _MAX_FICHIERS_INSPECTES:
        ouverts += [p for p in paths if p not in ouverts and programmes_utilisant([p])]
    return ouverts


def _restart_manager(paths: list[Path]) -> list[str]:  # pragma: no cover - Windows
    """Interroge le Gestionnaire de redémarrage de Windows (rstrtmgr.dll)."""
    import ctypes
    from ctypes import wintypes

    class RM_UNIQUE_PROCESS(ctypes.Structure):  # noqa: N801 - nom de l'API Windows
        _fields_ = [("dwProcessId", wintypes.DWORD), ("ProcessStartTime", wintypes.FILETIME)]

    class RM_PROCESS_INFO(ctypes.Structure):  # noqa: N801
        _fields_ = [
            ("Process", RM_UNIQUE_PROCESS),
            ("strAppName", wintypes.WCHAR * 256),  # CCH_RM_MAX_APP_NAME + 1
            ("strServiceShortName", wintypes.WCHAR * 64),  # CCH_RM_MAX_SVC_NAME + 1
            ("ApplicationType", ctypes.c_int),  # RM_APP_TYPE
            ("AppStatus", wintypes.ULONG),
            ("TSSessionId", wintypes.DWORD),
            ("bRestartable", wintypes.BOOL),
        ]

    rm = ctypes.WinDLL("rstrtmgr", use_last_error=True)
    # DWORD RmStartSession(DWORD *pSessionHandle, DWORD dwSessionFlags, WCHAR strSessionKey[])
    rm.RmStartSession.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
                                  wintypes.LPWSTR]
    rm.RmStartSession.restype = wintypes.DWORD
    # DWORD RmRegisterResources(DWORD, UINT nFiles, LPCWSTR rgsFileNames[],
    #     UINT nApplications, RM_UNIQUE_PROCESS rgApplications[],
    #     UINT nServices, LPCWSTR rgsServiceNames[])
    rm.RmRegisterResources.argtypes = [
        wintypes.DWORD, wintypes.UINT, ctypes.POINTER(wintypes.LPCWSTR),
        wintypes.UINT, ctypes.POINTER(RM_UNIQUE_PROCESS),
        wintypes.UINT, ctypes.POINTER(wintypes.LPCWSTR),
    ]
    rm.RmRegisterResources.restype = wintypes.DWORD
    # DWORD RmGetList(DWORD, UINT *pnProcInfoNeeded, UINT *pnProcInfo,
    #     RM_PROCESS_INFO rgAffectedApps[], LPDWORD lpdwRebootReasons)
    rm.RmGetList.argtypes = [
        wintypes.DWORD, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT),
        ctypes.POINTER(RM_PROCESS_INFO), ctypes.POINTER(wintypes.DWORD),
    ]
    rm.RmGetList.restype = wintypes.DWORD
    rm.RmEndSession.argtypes = [wintypes.DWORD]
    rm.RmEndSession.restype = wintypes.DWORD

    error_more_data = 234
    session = wintypes.DWORD(0)
    key = ctypes.create_unicode_buffer(64)  # CCH_RM_SESSION_KEY (33) suffit
    if rm.RmStartSession(ctypes.byref(session), 0, key) != 0:
        return []
    try:
        names = (wintypes.LPCWSTR * len(paths))(*[str(p) for p in paths])
        if rm.RmRegisterResources(session, len(paths), names, 0, None, 0, None) != 0:
            return []
        infos = (RM_PROCESS_INFO * 0)()
        needed, count, reasons = wintypes.UINT(0), wintypes.UINT(0), wintypes.DWORD(0)
        for _ in range(5):  # la liste peut grandir entre deux appels : on réessaie
            count.value = len(infos)
            status = rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count),
                                  infos, ctypes.byref(reasons))
            if status == 0:
                break
            if status != error_more_data:
                return []
            infos = (RM_PROCESS_INFO * (needed.value + 2))()
        else:
            return []
        seen: list[str] = []
        for info in infos[: count.value]:
            name = info.strAppName.strip() or _nom_processus(info.Process.dwProcessId)
            if name and name not in seen:
                seen.append(name)
        return seen
    finally:
        rm.RmEndSession(session)


def _nom_processus(pid: int) -> str:  # pragma: no cover - Windows
    """Nom de l'exécutable d'un processus (ex. « Acrobat.exe »), ou ``""``."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL

    process_query_limited_information = 0x1000
    handle = kernel.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name
        return ""
    finally:
        kernel.CloseHandle(handle)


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
    """Vrai si ``path`` n'est pas verrouillé par un autre programme (ou est absent).

    Un fichier en lecture seule n'est pas « verrouillé » : voir :func:`en_lecture_seule`.
    """
    path = Path(path)
    if not path.is_file():
        return True
    try:
        if not os.access(path, os.W_OK):
            return True  # lecture seule : autre cause, signalée à part
        # Ouvrir en écriture sans rien modifier : échoue si un programme le verrouille.
        with open(path, "r+b"):
            pass
        return True
    except PermissionError:
        return False
    except OSError:
        return True


def en_lecture_seule(path: Path) -> bool:
    """Vrai si ``path`` existe mais ne peut pas être modifié, déplacé ou remplacé
    faute de droits : fichier « Lecture seule », ou dossier qui le contient protégé.

    Sous Windows, ``os.access`` lit l'attribut « Lecture seule » des fichiers.
    """
    path = Path(path)
    if not path.exists():
        return False
    if path.is_file() and not os.access(path, os.W_OK):
        return True
    return not os.access(path.parent, os.W_OK)


def verifier_libres(paths: list[Path], action: str) -> None:
    """Lève :class:`FichierOccupe` si l'un des fichiers ``paths`` est verrouillé ailleurs
    ou ne peut pas être remplacé (lecture seule, droits insuffisants)."""
    paths = [Path(p) for p in paths]
    proteges = [p for p in paths if en_lecture_seule(p)]
    occupes = [p for p in paths if p not in proteges and not est_libre(p)]
    if occupes or proteges:
        raise FichierOccupe(action, occupes, programmes_utilisant(occupes),
                            lecture_seule=proteges)


def occupe(action: str, paths: list[Path]) -> FichierOccupe:
    """Construit l'erreur :class:`FichierOccupe` pour ``paths`` (fichiers ou dossiers).

    Cherche, parmi les fichiers concernés, ceux qui sont ouverts et les programmes
    qui les tiennent. Si rien n'est ouvert mais que des fichiers ou dossiers sont en
    lecture seule, c'est ce que dit le message.
    """
    fichiers = [f for p in paths for f in _fichiers_de(p)]
    proteges = [Path(p) for p in paths if en_lecture_seule(p)]
    ouverts = fichiers_ouverts([f for f in fichiers if f not in proteges])
    programmes = programmes_utilisant(ouverts or fichiers[:_MAX_FICHIERS_INSPECTES])
    return FichierOccupe(action, ouverts, programmes, lecture_seule=proteges)


def deplacer(src: Path, dest: Path, action: str) -> Path:
    """Déplace / renomme ``src`` en ``dest`` (même disque) **sans jamais copier**.

    Contrairement à ``shutil.move``, ne se replie pas sur « copier puis effacer »
    (source des doublons) : soit le déplacement réussit, soit rien ne change et
    :class:`FichierOccupe` explique quel fichier bloque. ``dest`` ne doit pas exister.
    """
    src, dest = Path(src), Path(dest)
    if not src.exists():  # renommé ou déplacé à la main pendant que l'appli est ouverte
        raise FileNotFoundError(
            f"Impossible {de(action)} : le dossier ou fichier « {src.name} » est introuvable "
            "(il a sans doute été renommé ou déplacé dans l'Explorateur de fichiers). "
            "Rien n'a été modifié ; le journal va être relu.")
    if dest.exists():
        raise FileExistsError(f"« {dest.name} » existe déjà : rien n'a été déplacé.")
    for essai in range(_ESSAIS):
        try:
            os.rename(src, dest)
            return dest
        except PermissionError as exc:
            if essai + 1 < _ESSAIS:
                time.sleep(_PAUSE_S)
                continue
            raise occupe(action, [src]) from exc
    raise AssertionError("inaccessible")  # pragma: no cover


def meme_contenu(a: Path, b: Path) -> bool:
    """Vrai si deux fichiers ont exactement le même contenu."""
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def cle_naturelle(nom: str) -> list:
    """Clé de tri « naturel » : « Activité 2 » avant « Activité 10 »."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower())
            for t in re.split(r"(\d+)", nom) if t]
