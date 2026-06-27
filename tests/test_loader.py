"""Tests de la découverte et du chargement des activités (`journal.loader`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from journal.loader import find_activity_dirs, load_activity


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
