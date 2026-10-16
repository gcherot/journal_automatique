"""Tests de gestion d'erreur d'écriture (PDF de sortie verrouillé / ouvert)."""

from __future__ import annotations

import builtins
import sys
from pathlib import Path

from journal import cli

# Le lanceur generer_journal.py est à la racine du dépôt.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import generer_journal  # noqa: E402


def _raise_permission(**_kwargs):
    raise PermissionError(13, "Permission denied")


def test_cli_main_reports_locked_file(monkeypatch, capsys, tmp_path) -> None:
    """La commande `journal` affiche un message clair si le PDF est verrouillé."""
    monkeypatch.setattr(cli, "run", _raise_permission)
    rc = cli.main(["dossier", "--out", str(tmp_path / "journal.pdf")])
    assert rc == 1
    message = capsys.readouterr().err.lower()
    assert "ouvert" in message and "pdf" in message


def test_launcher_reports_locked_file(monkeypatch, capsys, tmp_path) -> None:
    """Le lanceur double-clic affiche un message clair (pas de plantage muet)."""
    monkeypatch.setattr(cli, "run", _raise_permission)
    # Le choix du dossier (fenêtre) est simulé ; la seule saisie est la pause finale.
    monkeypatch.setattr(generer_journal, "_choose_dir", lambda: tmp_path)
    monkeypatch.setattr(builtins, "input", lambda *_a, **_k: "")

    rc = generer_journal.main()
    assert rc == 1
    out = capsys.readouterr().out.lower()
    assert "ouvert" in out
