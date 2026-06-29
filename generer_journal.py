#!/usr/bin/env python3
"""Lanceur interactif du générateur de journal.

Demande le dossier du journal (les dossiers d'activités, et éventuellement une
couverture), génère le PDF, et l'enregistre **dans ce même dossier** sous le nom
``journal.pdf``. Pensé pour être lancé par double-clic (via les fichiers
``Generer_journal.command`` sur Mac ou ``generer_journal.bat`` sur Windows).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Racine du projet ; rend le paquet importable même sans installation préalable.
ROOT = Path(__file__).resolve().parent
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

#: Dossier proposé par défaut (modifiable : tape simplement un autre chemin).
DEFAULT_DIR = "examples"
#: Nom du PDF de sortie, créé dans le dossier choisi.
OUTPUT_NAME = "journal.pdf"


def _resolve_dir(saisie: str) -> Path:
    """Transforme la saisie en chemin de dossier absolu."""
    chemin = Path(saisie or DEFAULT_DIR).expanduser()
    if not chemin.is_absolute():
        # Relatif au dossier courant si présent, sinon à la racine du projet.
        if (Path.cwd() / chemin).exists():
            chemin = Path.cwd() / chemin
        else:
            chemin = ROOT / chemin
    return chemin.resolve()


def _pause() -> None:
    """Laisse la fenêtre ouverte après un double-clic."""
    try:
        input("\nAppuyez sur Entrée pour fermer…")
    except EOFError:
        pass


def main() -> int:
    print("=== Génération du journal de classe ===\n")
    try:
        from journal.cli import run
    except ImportError:
        print("Les bibliothèques nécessaires ne sont pas installées.")
        print("Ouvrez un terminal dans ce dossier et lancez d'abord :")
        print("    pip install -e .")
        _pause()
        return 1

    saisie = input(f"Dossier du journal [Entrée = {DEFAULT_DIR}] : ").strip()
    dossier = _resolve_dir(saisie)
    if not dossier.is_dir():
        print(f"\n❌ Dossier introuvable : {dossier}")
        _pause()
        return 1

    # Tailles uniformes (oui par défaut) : photos de même format à taille égale.
    rep = input("Photos de même taille (équité entre enfants) ? [O/n] : ").strip().lower()
    uniform = not rep.startswith("n")

    out_path = dossier / OUTPUT_NAME
    print(f"\nGénération en cours depuis : {dossier}")
    try:
        chemin = run(
            paths=[dossier], out_path=out_path, config_dir=ROOT / "config", uniform=uniform
        )
    except PermissionError:
        print(f"\n❌ Impossible d'écrire « {OUTPUT_NAME} ».")
        print(f"   Le fichier est probablement déjà ouvert dans un lecteur PDF :")
        print(f"   {out_path}")
        print("   Fermez-le, puis relancez la génération.")
        _pause()
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print(f"\n❌ Erreur : {exc}")
        _pause()
        return 1
    except OSError as exc:
        print(f"\n❌ Impossible d'écrire le PDF ({out_path}) : {exc}")
        _pause()
        return 1

    print(f"\n✅ PDF généré : {chemin}")
    _pause()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
