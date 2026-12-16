"""Dossiers du journal : noms « Activité NN », ordre des pages, fichiers ouverts.

Les tests marqués « Windows » ouvrent réellement des fichiers dans un autre
processus ; ils tournent lors de la construction de l'application sur GitHub.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest
from PIL import Image

import journal.fichiers as fichiers
from journal.fichiers import FichierOccupe, cle_naturelle, programmes_utilisant
from journal.loader import find_activity_dirs
from journal.projet import Journal, Page

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows seulement")


def _photo(path, size=(400, 300), color=(120, 160, 200)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def _page_dir(root, name, titre=""):
    """Crée un dossier d'activité « à la main » (comme dans l'Explorateur)."""
    d = root / name
    (d / "photos").mkdir(parents=True)
    (d / "activite.toml").write_text(f'titre = "{titre or name}"\n', encoding="utf-8")
    return d


def _names(j: Journal) -> list[str]:
    return [p.folder.name for p in j.activities]


def _tree(root) -> list[str]:
    """Tout le contenu du journal (la corbeille vide, créée d'avance, ne compte pas)."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.name != ".corbeille")


# --------------------------------------------------------------------------- #
# Noms et ordre des pages
# --------------------------------------------------------------------------- #
def test_new_activities_are_named_with_two_digits(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    j.add_activity("B")
    assert _names(j) == ["Activité 01", "Activité 02"]
    assert j.cover.folder.name == "00_couverture"


def test_natural_sort_keeps_100_after_99(tmp_path) -> None:
    root = tmp_path / "j"
    for name in ("Activité 100", "Activité 99", "Activité 09", "Activité 10"):
        _page_dir(root, name)
    expected = ["Activité 09", "Activité 10", "Activité 99", "Activité 100"]
    assert [d.name for d in find_activity_dirs(root)] == expected
    assert _names(Journal(root)) == expected
    assert sorted(["Activité 100", "Activité 99"], key=cle_naturelle)[0] == "Activité 99"


def test_page_order_follows_folders_photos_by_date_inside(tmp_path, monkeypatch) -> None:
    """12 activités dont les photos sont de plus en plus anciennes : l'ordre des pages
    reste celui des dossiers ; dans une page, les photos sont triées par date."""
    import journal.cli as cli
    from journal.resources import config_dir

    seen: list[tuple[str, list[str]]] = []
    real = cli.build_page_layout

    def spy(activity, photos, config):
        seen.append((activity.source_dir.name, [p.path.name for p in photos]))
        return real(activity, photos, config)

    monkeypatch.setattr(cli, "build_page_layout", spy)
    j = Journal.create(tmp_path / "j")
    j.activities[0].values["titre"] = "Page 1"
    base = 2_000_000_000
    for k in range(1, 13):
        page = j.activities[0] if k == 1 else j.add_activity(f"Page {k}")
        # Photos de la page k plus anciennes que celles de la page k-1 ; dans la
        # page, « c » est la plus ancienne et « a » la plus récente.
        for rank, letter in enumerate("abc"):
            photo = _photo(tmp_path / "src" / f"{k}{letter}.jpg", color=(k * 10, rank * 50, 90))
            stamp = base - k * 100_000 - rank * 1000
            os.utime(photo, (stamp, stamp))
            page.add_photos([photo])
        page.save()
    cli.run([j.root], j.root / "journal.pdf", config_dir())
    assert [name for name, _ in seen] == [f"Activité {n:02d}" for n in range(1, 13)]
    for k, (_name, photos) in enumerate(seen, start=1):
        assert photos == [f"{k}c.jpg", f"{k}b.jpg", f"{k}a.jpg"]


def test_add_activity_never_creates_a_copy_name(tmp_path) -> None:
    root = tmp_path / "j"
    _page_dir(root, "Activité 01")
    _page_dir(root, "Activité 03")  # trou : « Activité 02 » manque
    j = Journal(root)
    page = j.add_activity("Nouvelle")
    assert page.folder.name == "Activité 04"  # à la fin, jamais « Activité 03 (2) »


# --------------------------------------------------------------------------- #
# Remise en ordre à l'ouverture
# --------------------------------------------------------------------------- #
def test_v1_journal_is_renamed_in_same_order(tmp_path) -> None:
    root = tmp_path / "j"
    (root / "00_couverture").mkdir(parents=True)
    (root / "00_couverture" / "couverture.toml").write_text('titre = "J"\n', encoding="utf-8")
    for name, titre in (("01_nouvelle_activite", "Un"), ("02_activite", "Deux"),
                        ("10_lecture", "Trois"), ("03_c_est_la_rentree", "Entre")):
        _page_dir(root, name, titre)
    j = Journal(root)
    result = j.ranger_dossiers()
    assert result.ancien_format and not result.avertir and result.erreur is None
    assert _names(j) == ["Activité 01", "Activité 02", "Activité 03", "Activité 04"]
    assert [p.label for p in j.activities] == ["Un", "Deux", "Entre", "Trois"]
    assert j.cover.folder.name == "00_couverture"
    assert "renommés « Activité 01 »" in result.message()
    # Rouvert ensuite : plus rien à faire, plus de message.
    again = Journal(root).ranger_dossiers()
    assert again.message() == "" and again.renommages == []


def test_regular_journal_needs_nothing(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    j.add_activity("B")
    result = Journal(j.root).ranger_dossiers()
    assert result.message() == "" and not result.avertir


def test_hand_renamed_folder_warns_and_goes_last(tmp_path) -> None:
    root = tmp_path / "j"
    _page_dir(root, "Activité 01", "Lecture")
    _page_dir(root, "Activité 02 - Copie", "Copie de la peinture")
    _page_dir(root, "Activité 02", "Peinture")
    _page_dir(root, "Sortie au zoo", "Les animaux")
    _page_dir(root, "Activité 04", "Jardinage")
    j = Journal(root)
    result = j.ranger_dossiers()
    assert result.avertir and result.erreur is None
    assert [name for name, _ in result.manuels] == ["Activité 02 - Copie", "Sortie au zoo"]
    assert [p.label for p in j.activities] == [
        "Lecture", "Peinture", "Jardinage", "Copie de la peinture", "Les animaux"]
    assert _names(j) == [f"Activité {n:02d}" for n in range(1, 6)]
    assert result.a_la_fin == [("Activité 02 - Copie", "Activité 04", 4),
                               ("Sortie au zoo", "Activité 05", 5)]
    text = result.message()
    assert "à la main" in text and "déconseillé" in text
    assert "« ▲ Monter », « ▼ Descendre » et « + Activité »" in text
    assert "« Sortie au zoo » est devenu « Activité 05 », placé à la fin du journal" in text
    # Rien n'est perdu : toujours 5 pages, relues depuis le disque.
    assert len(Journal(root).activities) == 5


def test_numbering_gap_warns(tmp_path) -> None:
    root = tmp_path / "j"
    _page_dir(root, "Activité 01", "Un")
    _page_dir(root, "Activité 03", "Trois")
    j = Journal(root)
    result = j.ranger_dossiers()
    assert result.trous and result.avertir
    assert _names(j) == ["Activité 01", "Activité 02"]
    assert [p.label for p in j.activities] == ["Un", "Trois"]
    assert "numérotation" in result.message()


def test_folder_without_page_file_is_reported(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    _photo(j.root / "Photos de la sortie" / "IMG_1.jpg")
    (j.root / "Dossier vide").mkdir()
    result = Journal(j.root).ranger_dossiers()
    assert result.ignores == ["Photos de la sortie"]
    assert "Photos de la sortie" in result.message()
    assert (j.root / "Photos de la sortie" / "IMG_1.jpg").is_file()  # pas touché


def test_interrupted_rename_is_recovered(tmp_path) -> None:
    """Un dossier provisoire caché (renommage interrompu) redevient une page."""
    j = Journal.create(tmp_path / "j")
    hidden = _page_dir(j.root, ".renommage_0", "Perdue")
    _photo(hidden / "photos" / "a.jpg")
    j = Journal(j.root)
    result = j.ranger_dossiers()
    assert [p.label for p in j.activities][-1] == "Perdue"
    assert _names(j) == ["Activité 01", "Activité 02"]
    assert result.avertir
    assert len(j.activities[-1].photos()) == 1


# --------------------------------------------------------------------------- #
# Fichiers ouverts : tout ou rien, jamais de doublon
# --------------------------------------------------------------------------- #
def _flaky_rename(monkeypatch, fail_on: set[int]):
    """Fait échouer certains renommages, comme un fichier ouvert sous Windows."""
    real = os.rename
    calls = {"n": 0}

    def rename(a, b):
        calls["n"] += 1
        if calls["n"] in fail_on:
            raise PermissionError(13, "Le fichier est utilisé par un autre processus")
        return real(a, b)

    monkeypatch.setattr(fichiers, "_PAUSE_S", 0.0)
    monkeypatch.setattr(fichiers.os, "rename", rename)
    return real


def test_move_with_busy_folder_changes_nothing(tmp_path, monkeypatch) -> None:
    j = Journal.create(tmp_path / "j")
    j.add_activity("B")
    third = j.add_activity("C")
    before = _tree(j.root)
    # 2e renommage refusé (3 essais : appels 2, 3 et 4).
    real = _flaky_rename(monkeypatch, {2, 3, 4})
    with pytest.raises(FichierOccupe, match="Rien n'a été modifié"):
        j.move(third, -2)
    monkeypatch.setattr(fichiers.os, "rename", real)
    assert _tree(j.root) == before  # tout est revenu en place
    assert [p.label for p in j.activities] == ["(activité sans titre)", "B", "C"]
    assert [p.label for p in Journal(j.root).activities] == ["(activité sans titre)", "B", "C"]


def test_remove_page_busy_changes_nothing(tmp_path, monkeypatch) -> None:
    j = Journal.create(tmp_path / "j")
    second = j.add_activity("B")
    j.add_activity("C")
    before = _tree(j.root)
    real = _flaky_rename(monkeypatch, {1, 2, 3})  # la page elle-même est bloquée
    with pytest.raises(FichierOccupe):
        j.remove_page(second)
    monkeypatch.setattr(fichiers.os, "rename", real)
    assert _tree(j.root) == before and len(j.activities) == 3

    # La page part bien, mais la suivante (« Activité 03 ») est bloquée : annulé.
    real = _flaky_rename(monkeypatch, {2, 3, 4})
    with pytest.raises(FichierOccupe):
        j.remove_page(second)
    monkeypatch.setattr(fichiers.os, "rename", real)
    assert _tree(j.root) == before
    assert [p.label for p in j.activities] == ["(activité sans titre)", "B", "C"]


def test_remove_photo_busy_never_copies(tmp_path, monkeypatch) -> None:
    j = Journal.create(tmp_path / "j")
    page = j.activities[0]
    (photo,) = page.add_photos([_photo(tmp_path / "src" / "a.jpg")])
    _flaky_rename(monkeypatch, {1, 2, 3})
    with pytest.raises(FichierOccupe, match="a.jpg"):
        page.remove_photo(photo, j.trash)
    assert photo.is_file()
    assert not any(j.trash.rglob("*.jpg"))  # aucune copie de secours


def test_transient_lock_is_retried(tmp_path, monkeypatch) -> None:
    """Un blocage passager (antivirus, vignettes) ne gêne pas : on réessaie."""
    j = Journal.create(tmp_path / "j")
    page = j.activities[0]
    (photo,) = page.add_photos([_photo(tmp_path / "src" / "a.jpg")])
    _flaky_rename(monkeypatch, {1})
    moved = page.remove_photo(photo, j.trash)
    assert moved.is_file() and not photo.exists()


def test_open_journal_with_busy_folder_changes_nothing(tmp_path, monkeypatch) -> None:
    root = tmp_path / "j"
    _page_dir(root, "01_lecture", "Lecture")
    _page_dir(root, "02_jardin", "Jardin")
    before = _tree(root)
    _flaky_rename(monkeypatch, {2, 3, 4})
    result = Journal(root).ranger_dossiers()
    assert isinstance(result.erreur, FichierOccupe)
    assert _tree(root) == before
    assert "prochaine ouverture" in result.message()


def test_same_photo_added_twice_is_not_duplicated(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    page = j.activities[0]
    src = _photo(tmp_path / "src" / "IMG_1.jpg")
    copy = tmp_path / "ailleurs" / "IMG_1 - Copie.jpg"
    copy.parent.mkdir()
    copy.write_bytes(src.read_bytes())
    assert len(page.add_photos([src, src])) == 1
    assert page.add_photos([src, copy]) == []
    # Même en choisissant les photos déjà copiées dans le journal.
    assert page.add_photos(page.photos()) == []
    assert [p.name for p in page.photos()] == ["IMG_1.jpg"]


def test_generate_refuses_when_pdf_is_open(tmp_path, monkeypatch) -> None:
    j = Journal.create(tmp_path / "j")
    j.activities[0].values["titre"] = "T"
    j.activities[0].add_photos([_photo(tmp_path / "src" / "a.jpg")])
    j.pdf_path.write_bytes(b"ancien")
    monkeypatch.setattr(fichiers, "est_libre", lambda p: p.name != "journal.pdf")
    with pytest.raises(FichierOccupe, match="journal.pdf"):
        j.generate()
    assert j.pdf_path.read_bytes() == b"ancien"
    assert not j.pptx_path.exists()  # rien n'a commencé


def test_busy_message_is_clear() -> None:
    exc = FichierOccupe("supprimer la page « Lecture »", [fichiers.Path("C:/j/a.jpg")],
                        ["Photos Microsoft"])
    text = str(exc)
    assert text.startswith("Impossible de supprimer la page « Lecture »")
    assert "Photos Microsoft" in text and "a.jpg" in text and "Errno" not in text


# --------------------------------------------------------------------------- #
# Windows : vrais fichiers ouverts dans un autre programme
# --------------------------------------------------------------------------- #
def _hold_open(path):
    """Lance un autre programme (Python) qui garde ``path`` ouvert."""
    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; f = open(sys.argv[1], 'rb'); print('ok', flush=True); sys.stdin.read()",
         str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "ok"
    return proc


def _release(proc) -> None:
    proc.stdin.close()
    proc.wait(timeout=10)
    time.sleep(0.2)


@windows
def test_windows_restart_manager_names_the_program(tmp_path) -> None:
    photo = _photo(tmp_path / "ouverte.jpg")
    proc = _hold_open(photo)
    try:
        programmes = programmes_utilisant([photo])
        assert programmes, "le Gestionnaire de redémarrage n'a trouvé aucun programme"
        assert fichiers.fichiers_ouverts([photo, _photo(tmp_path / "libre.jpg")]) == [photo]
    finally:
        _release(proc)
    assert programmes_utilisant([photo]) == []


@windows
def test_windows_open_photo_blocks_cleanly(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(fichiers, "_PAUSE_S", 0.05)
    j = Journal.create(tmp_path / "j")
    j.add_activity("B")
    page = j.activities[0]
    (photo,) = page.add_photos([_photo(tmp_path / "src" / "a.jpg")])
    before = _tree(j.root)
    proc = _hold_open(photo)
    try:
        with pytest.raises(FichierOccupe) as info:
            page.remove_photo(photo, j.trash)
        assert "a.jpg" in str(info.value) and info.value.programmes
        with pytest.raises(FichierOccupe):
            j.move(j.activities[1], -1)
        with pytest.raises(FichierOccupe):
            j.remove_page(page)
        assert _tree(j.root) == before  # rien n'a bougé, aucun doublon
    finally:
        _release(proc)
    j.move(j.activities[1], -1)  # une fois la photo fermée, tout fonctionne
    assert [p.label for p in j.activities] == ["B", "(activité sans titre)"]
    assert len(list(j.root.rglob("a*.jpg"))) == 1


@windows
def test_windows_generate_detects_open_output(tmp_path) -> None:
    j = Journal.create(tmp_path / "j")
    j.activities[0].values["titre"] = "T"
    j.activities[0].add_photos([_photo(tmp_path / "src" / "a.jpg")])
    j.generate()
    # Comme PowerPoint : fichier ouvert sans partage, impossible à remplacer.
    import msvcrt  # noqa: F401 - présent sous Windows seulement

    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import sys, ctypes; k = ctypes.windll.kernel32; "
         "k.CreateFileW.restype = ctypes.c_void_p; "
         "h = k.CreateFileW(sys.argv[1], 0xC0000000, 0, None, 3, 0x80, None); "
         "print('ok', flush=True); sys.stdin.read()",
         str(j.pptx_path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "ok"
    try:
        with pytest.raises(FichierOccupe, match="journal.pptx"):
            j.generate()
    finally:
        _release(proc)
    assert j.generate().is_file()


def test_page_load_roundtrip_unchanged(tmp_path) -> None:
    """Le renommage des dossiers ne touche pas au contenu des pages."""
    root = tmp_path / "j"
    d = _page_dir(root, "03_peinture", "Peinture")
    _photo(d / "photos" / "x.jpg")
    j = Journal(root)
    j.ranger_dossiers()
    page = Page.load(root / "Activité 01")
    assert page.label == "Peinture" and [p.name for p in page.photos()] == ["x.jpg"]
