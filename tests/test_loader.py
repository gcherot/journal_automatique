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


def test_hidden_macos_files_are_ignored(tmp_path) -> None:
    """Les fichiers « ._IMG.jpg » créés par macOS ne bloquent pas la génération."""
    act = _make_activity_dir(tmp_path / "a", n_photos=2)
    (act / "photos" / "._p0.jpg").write_bytes(b"\x00\x05\x16\x07")
    (act / "photos" / ".DS_Store").write_bytes(b"x")
    assert [p.name for p in load_activity(act).photo_paths] == ["p0.jpg", "p1.jpg"]


def test_unknown_files_are_reported(tmp_path, capsys) -> None:
    """Un fichier non reconnu est signalé (une photo ne disparaît pas en silence)."""
    act = _make_activity_dir(tmp_path / "a", n_photos=1)
    (act / "photos" / "video.mp4").write_bytes(b"x")
    load_activity(act)
    assert "video.mp4" in capsys.readouterr().err


def test_cover_special_images_not_in_mosaic(tmp_path) -> None:
    """Le logo et l'avatar placés dans photos/ ne sont pas répétés dans la mosaïque."""
    cover = _make_cover_dir(tmp_path / "c")
    for name in ("logo.png", "celeste.jpg"):
        Image.new("RGB", (300, 300)).save(cover / "photos" / name)
    with open(cover / "couverture.toml", "a", encoding="utf-8") as fh:
        fh.write('logo = "logo.png"\nphoto_ronde = "celeste.jpg"\n')
    loaded = load_cover(cover)
    assert [p.name for p in loaded.photo_paths] == ["c0.jpg"]


def test_cover_without_photos_is_allowed(tmp_path) -> None:
    """Une couverture sans photo est acceptée (bandeau et titre seuls)."""
    cover = tmp_path / "c"
    cover.mkdir()
    (cover / "couverture.toml").write_text('titre = "JOURNAL"\n', encoding="utf-8")
    assert load_cover(cover).photo_paths == []


def test_toml_with_bom_or_ansi(tmp_path) -> None:
    """Un fichier enregistré par le Bloc-notes (BOM ou ANSI) est lu correctement."""
    act = _make_activity_dir(tmp_path / "a")
    (act / "activite.toml").write_bytes('﻿titre = "Été"\n'.encode())
    assert load_activity(act).title == "Été"
    (act / "activite.toml").write_bytes('titre = "Été"\n'.encode("cp1252"))
    assert load_activity(act).title == "Été"
