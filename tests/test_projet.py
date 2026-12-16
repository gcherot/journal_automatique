"""Tests de la gestion d'un journal par l'application (`journal.projet`)."""

from __future__ import annotations

import os
import tomllib

from PIL import Image

from journal.loader import find_activity_dirs, find_cover_dir, load_activity, load_cover
from journal.projet import Journal, Page, _toml_string


def _photo(path, size=(400, 300)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (120, 160, 200)).save(path)
    return path


def test_create_makes_cover_and_activity(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    assert j.cover is not None and len(j.activities) == 1
    # Organisation de dossiers lisible par le générateur.
    assert find_cover_dir(j.root) == j.cover.folder
    assert find_activity_dirs(j.root) == [j.activities[0].folder]


def test_texts_round_trip_with_special_characters(tmp_path) -> None:
    """Guillemets, retours à la ligne, accents : relus à l'identique par le générateur."""
    j = Journal.create(tmp_path / "j")
    page = j.activities[0]
    page.values["titre"] = 'Le « grand » jeu "secret"'
    page.values["description"] = "Ligne 1\nLigne 2 avec \\ antislash\tet tabulation."
    page.add_photos([_photo(tmp_path / "src" / "a.jpg")])
    page.save()
    act = load_activity(page.folder)
    assert act.title == page.values["titre"]
    assert act.description == page.values["description"]


def test_toml_string_is_valid_toml() -> None:
    for value in ['"', "\\", "é\nà", "\x01", "emoji 🎉"]:
        assert tomllib.loads(f"x = {_toml_string(value)}")["x"] == value


def test_add_photos_copies_keeps_date_and_no_duplicates(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    page = j.activities[0]
    src = _photo(tmp_path / "src" / "IMG_1.jpg")
    os.utime(src, (1_600_000_000, 1_600_000_000))
    first = page.add_photos([src, tmp_path / "src" / "absent.jpg"])
    again = page.add_photos([src])  # même photo ajoutée une 2e fois : ignorée
    other = _photo(tmp_path / "autre" / "IMG_1.jpg", size=(300, 400))  # même nom, autre photo
    renamed = page.add_photos([other])
    assert src.exists()  # l'original reste en place
    assert again == []
    assert [p.name for p in page.photos()] == ["IMG_1 (2).jpg", "IMG_1.jpg"]
    assert first[0].stat().st_mtime == 1_600_000_000  # date conservée (tri chronologique)
    assert renamed[0].name == "IMG_1 (2).jpg"


def test_remove_photo_goes_to_trash(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    page = j.activities[0]
    (photo,) = page.add_photos([_photo(tmp_path / "src" / "a.jpg")])
    moved = page.remove_photo(photo, j.trash)
    assert moved.exists() and not photo.exists() and page.photos() == []
    # La corbeille (dossier caché) n'est pas prise pour une page.
    assert find_activity_dirs(j.root) == [page.folder]


def test_reorder_and_remove_pages_renumber_folders(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    j.activities[0].values["titre"] = "Premier"
    j.activities[0].save()
    second = j.add_activity("Deuxième")
    third = j.add_activity("Troisième")
    j.move(third, -2)
    assert [p.label for p in j.activities] == ["Troisième", "Premier", "Deuxième"]
    assert [p.folder.name for p in j.activities] == ["Activité 01", "Activité 02", "Activité 03"]
    # Le générateur lit les pages dans le même ordre.
    names = [Page.load(d).label for d in find_activity_dirs(j.root)]
    assert names == ["Troisième", "Premier", "Deuxième"]

    j.remove_page(second)
    assert [p.label for p in j.activities] == ["Troisième", "Premier"]
    assert any(j.trash.iterdir())
    # Rechargé depuis le disque : même état.
    assert [p.label for p in Journal(j.root).activities] == ["Troisième", "Premier"]


def test_cover_logo_and_round_photo_not_in_mosaic(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    cover = j.cover
    cover.add_photos([_photo(tmp_path / "src" / "m.jpg")])
    cover.set_special_image("logo", _photo(tmp_path / "src" / "logo.png"))
    cover.set_special_image("photo_ronde", _photo(tmp_path / "src" / "tete.jpg"))
    cover.save()
    loaded = load_cover(cover.folder)
    assert loaded.logo is not None and loaded.round_photo is not None
    assert [p.name for p in loaded.photo_paths] == ["m.jpg"]
    assert [p.name for p in Page.load(cover.folder).photos()] == ["m.jpg"]


def test_problems_and_generate(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    assert any("aucune photo" in msg for _page, msg in j.problems())
    j.activities[0].values["titre"] = "Titre"
    j.activities[0].add_photos([_photo(tmp_path / "src" / f"{i}.jpg") for i in range(3)])
    assert j.problems() == []
    steps: list[str] = []
    pdf = j.generate(progress=steps.append)
    assert pdf.is_file() and pdf.with_suffix(".pptx").is_file()
    assert steps[0].startswith("Page 1/2")
