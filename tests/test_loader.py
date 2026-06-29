"""Tests de la découverte et du chargement des activités (`journal.loader`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from journal.loader import (
    find_activity_dirs,
    find_cover_dir,
    inherit_header,
    load_activity,
    load_cover,
)
from journal.models import Activity


def _make_activity_dir(directory: Path, title: str = "Titre", n_photos: int = 3) -> Path:
    photos = directory / "photos"
    photos.mkdir(parents=True)
    for i in range(n_photos):
        Image.new("RGB", (800, 600), (120, 140, 160)).save(photos / f"p{i}.jpg")
    (directory / "activite.toml").write_text(
        f'titre = "{title}"\ndescription = "desc"\n', encoding="utf-8"
    )
    return directory


def test_single_activity_dir(tmp_path) -> None:
    act = _make_activity_dir(tmp_path / "act")
    assert find_activity_dirs(act) == [act.resolve()]


def test_parent_dir_returns_sorted_children(tmp_path) -> None:
    _make_activity_dir(tmp_path / "02_b")
    _make_activity_dir(tmp_path / "01_a")
    _make_activity_dir(tmp_path / "03_c")
    found = find_activity_dirs(tmp_path)
    assert [p.name for p in found] == ["01_a", "02_b", "03_c"]


def test_load_activity_reads_header_fields(tmp_path) -> None:
    directory = tmp_path / "act"
    directory.mkdir()
    (directory / "photos").mkdir()
    Image.new("RGB", (800, 600), (1, 2, 3)).save(directory / "photos" / "p.jpg")
    (directory / "activite.toml").write_text(
        'titre = "T"\ndescription = "D"\n'
        'domaine = "Explorer"\nclasse = "TPS"\nperiode = "Mars"\n',
        encoding="utf-8",
    )
    activity = load_activity(directory)
    assert activity.domaine == "Explorer"
    assert activity.classe == "TPS"
    assert activity.periode == "Mars"


def test_missing_dir_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        find_activity_dirs(tmp_path / "nope")


def test_malformed_toml_error_names_the_file(tmp_path) -> None:
    """Une erreur de syntaxe TOML mentionne le chemin du fichier fautif."""
    directory = tmp_path / "act"
    (directory / "photos").mkdir(parents=True)
    Image.new("RGB", (800, 600), (1, 2, 3)).save(directory / "photos" / "p.jpg")
    # Retour à la ligne non échappé dans une chaîne mono-ligne → erreur de syntaxe.
    (directory / "activite.toml").write_text('titre = "ligne\nsuite"\n', encoding="utf-8")

    with pytest.raises(ValueError) as excinfo:
        load_activity(directory)
    message = str(excinfo.value)
    assert "activite.toml" in message
    assert str(directory) in message


def _make_cover_dir(directory: Path) -> Path:
    photos = directory / "photos"
    photos.mkdir(parents=True)
    Image.new("RGB", (1200, 800), (200, 180, 120)).save(photos / "c0.jpg")
    (directory / "couverture.toml").write_text(
        'titre = "JOURNAL"\nsous_titre = "Sous-titre"\nnumero = "4"\n', encoding="utf-8"
    )
    return directory


def test_find_cover_dir_in_parent(tmp_path) -> None:
    """Un sous-dossier de couverture est détecté ; il n'est pas vu comme activité."""
    _make_cover_dir(tmp_path / "00_couverture")
    _make_activity_dir(tmp_path / "01_act")
    cover = find_cover_dir(tmp_path)
    assert cover is not None and cover.name == "00_couverture"
    # La couverture ne doit pas figurer parmi les activités.
    assert [p.name for p in find_activity_dirs(tmp_path)] == ["01_act"]


def test_find_cover_dir_none_when_absent(tmp_path) -> None:
    _make_activity_dir(tmp_path / "01_act")
    assert find_cover_dir(tmp_path) is None


def _activity(classe: str = "", periode: str = "") -> Activity:
    return Activity(
        title="T", description="D", photo_paths=[], source_dir=Path("."),
        classe=classe, periode=periode,
    )


def test_inherit_header_fills_empty_fields() -> None:
    act = inherit_header(_activity(), classe="TPS PS", periode="Mars avril")
    assert act.classe == "TPS PS"
    assert act.periode == "Mars avril"


def test_inherit_header_keeps_own_values() -> None:
    act = inherit_header(_activity(classe="GS", periode="Mai"), classe="TPS", periode="Mars")
    assert act.classe == "GS"  # la valeur propre à l'activité reste prioritaire
    assert act.periode == "Mai"


def test_load_cover_reads_fields(tmp_path) -> None:
    cover = load_cover(_make_cover_dir(tmp_path / "cov"))
    assert cover.title == "JOURNAL"
    assert cover.subtitle == "Sous-titre"
    assert cover.number == "4"
    assert len(cover.photo_paths) == 1
