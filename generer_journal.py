#!/usr/bin/env python3
"""Lanceur du générateur de journal (pensé pour un double-clic).

Déroulé :
1. une fenêtre demande de **choisir le dossier du journal** (celui qui contient
   les dossiers d'activités et, éventuellement, la couverture). Le dernier
   dossier utilisé est proposé par défaut ;
2. le journal est généré **dans ce même dossier** : ``journal.pdf`` (à imprimer)
   et ``journal.pptx`` (version PowerPoint modifiable à la main) ;
3. le dossier s'ouvre automatiquement à la fin.

Il est lancé par ``Generer_journal.command`` (Mac) ou ``generer_journal.bat``
(Windows), qui installent au besoin les bibliothèques nécessaires.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

# Racine du projet ; rend le paquet importable même sans installation préalable.
ROOT = Path(__file__).resolve().parent
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

#: Dossier proposé la toute première fois.
DEFAULT_DIR = ROOT / "examples"
#: Nom du PDF de sortie, créé dans le dossier choisi.
OUTPUT_NAME = "journal.pdf"
#: Petit fichier mémorisant le dernier dossier utilisé.
_LAST_DIR_FILE = ROOT / ".dernier_dossier"


def _last_dir() -> Path:
    """Dernier dossier utilisé (ou le dossier d'exemple)."""
    try:
        last = Path(_LAST_DIR_FILE.read_text(encoding="utf-8").strip())
        if last.is_dir():
            return last
    except OSError:
        pass
    return DEFAULT_DIR


def _remember(folder: Path) -> None:
    try:
        _LAST_DIR_FILE.write_text(str(folder), encoding="utf-8")
    except OSError:
        pass  # pas grave : on proposera simplement l'exemple la prochaine fois


def _choose_dir() -> Path | None:
    """Demande le dossier du journal : fenêtre de sélection, sinon saisie clavier."""
    initial = _last_dir()
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)  # la fenêtre passe devant le terminal
        chosen = filedialog.askdirectory(
            title="Choisissez le dossier du journal", initialdir=str(initial)
        )
        root.destroy()
        return Path(chosen) if chosen else None
    except Exception:
        # Pas d'interface graphique disponible : on demande le chemin au clavier.
        saisie = input(f"Dossier du journal [Entrée = {initial}] : ")
        saisie = _clean_typed_path(saisie)
        return Path(saisie).expanduser() if saisie else initial


def _clean_typed_path(saisie: str) -> str:
    """Nettoie un chemin tapé ou glissé-déposé dans le terminal.

    macOS l'entoure d'apostrophes ou échappe les espaces (« Mon\\ Journal ») ;
    Windows « Copier en tant que chemin » l'entoure de guillemets.
    """
    saisie = saisie.strip()
    if len(saisie) >= 2 and saisie[0] == saisie[-1] and saisie[0] in "'\"":
        saisie = saisie[1:-1]
    elif sys.platform != "win32":
        saisie = saisie.replace("\\ ", " ")
    return saisie


def _open_folder(folder: Path) -> None:
    """Ouvre le dossier dans le Finder / l'Explorateur (sans erreur si impossible)."""
    try:
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.run(["open", str(folder)], check=False)
        else:
            subprocess.run(["xdg-open", str(folder)], check=False)
    except Exception:
        pass


def _pause() -> None:
    """Laisse la fenêtre ouverte après un double-clic, pour lire les messages."""
    try:
        input("\nAppuyez sur Entrée pour fermer…")
    except EOFError:
        pass


def main() -> int:
    print("=== Génération du journal de classe ===\n")
    try:
        from journal.cli import run
    except ImportError:
        print("❌ Les bibliothèques nécessaires ne sont pas installées.")
        print("   Lancez le générateur par un double-clic sur « Generer_journal.command »")
        print("   (Mac) ou « generer_journal.bat » (Windows) : ils les installent seuls.")
        _pause()
        return 1

    dossier = _choose_dir()
    if dossier is None:
        print("Aucun dossier choisi : rien n'a été généré.")
        _pause()
        return 0
    dossier = dossier.resolve()
    if not dossier.is_dir():
        print(f"❌ Dossier introuvable : {dossier}")
        _pause()
        return 1

    out_path = dossier / OUTPUT_NAME
    print(f"Dossier : {dossier}")
    print("Génération en cours (analyse des photos : quelques secondes par page)…")
    try:
        chemin = run(paths=[dossier], out_path=out_path, config_dir=ROOT / "config")
    except PermissionError:
        print(f"\n❌ Impossible d'écrire « {OUTPUT_NAME} » ou « journal.pptx ».")
        print("   Le fichier est probablement ouvert (lecteur PDF ou PowerPoint) :")
        print(f"   {dossier}")
        print("   Fermez-le, puis relancez la génération.")
        _pause()
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"\n❌ {exc}")
        _pause()
        return 1
    except OSError as exc:
        print(f"\n❌ Impossible d'écrire le journal ({out_path}) : {exc}")
        _pause()
        return 1
    except Exception:  # erreur imprévue : on affiche tout, sans fermer la fenêtre
        import traceback

        traceback.print_exc()
        print("\n❌ Erreur inattendue. Envoyez une capture de ce message à la")
        print("   personne qui maintient le programme.")
        _pause()
        return 1

    _remember(dossier)
    print(f"\n✅ Journal à imprimer : {chemin}")
    print(f"   Version modifiable  : {chemin.with_suffix('.pptx')}")
    _open_folder(dossier)
    _pause()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
