"""Tests de l'analyse et du recadrage des photos (`journal.imaging`)."""

from __future__ import annotations

import pytest
from PIL import Image

from journal.imaging.analyze import analyze_all, classify_orientation, sort_chronologically
from journal.imaging.crop import compute_crop
from journal.models import Orientation, PhotoInfo, Rect


def test_classify_orientation_landscape() -> None:
    assert classify_orientation(1600, 900) is Orientation.LANDSCAPE


def test_classify_orientation_portrait() -> None:
    assert classify_orientation(900, 1600) is Orientation.PORTRAIT


def test_classify_orientation_square() -> None:
    assert classify_orientation(1000, 1000) is Orientation.SQUARE


def _photo(w: int, h: int) -> PhotoInfo:
    return PhotoInfo(
        path="x.jpg",  # type: ignore[arg-type]
        width_px=w,
        height_px=h,
        orientation=classify_orientation(w, h),
    )


def test_crop_always_gives_exact_ratio() -> None:
    """Le recadrage produit TOUJOURS le ratio de la case : jamais de déformation."""
    for w, h, target in [(1600, 900, 0.7), (900, 1600, 1.5), (1000, 1000, 1.33)]:
        crop = compute_crop(_photo(w, h), target_ratio=target, max_crop_ratio=0.15)
        assert abs((w * crop.w) / (h * crop.h) - target) < 1e-9


def test_crop_none_when_ratio_matches() -> None:
    """Aucune surface retirée si le ratio cible égale celui de la photo."""
    photo = _photo(1600, 900)
    crop = compute_crop(photo, target_ratio=1600 / 900, max_crop_ratio=0.15)
    assert crop.removed_ratio() < 1e-6


def test_crop_keeps_detected_head() -> None:
    """Une tête détectée en bas d'une photo portrait n'est pas coupée."""
    photo = _photo(900, 1600)
    photo.faces = [Rect(0.4, 0.85, 0.2, 0.14)]  # tête tout en bas
    crop = compute_crop(photo, target_ratio=900 / 1600 / 0.85, max_crop_ratio=0.15)
    assert crop.y + crop.h >= 0.99  # on a coupé en haut, pas en bas


def test_crop_without_face_protects_top() -> None:
    """Sans visage détecté, un rognage vertical se fait surtout en bas (têtes en haut)."""
    photo = _photo(900, 1600)
    crop = compute_crop(photo, target_ratio=900 / 1600 / 0.85, max_crop_ratio=0.15)
    removed_top = crop.y
    removed_bottom = 1.0 - (crop.y + crop.h)
    assert removed_top < removed_bottom


def test_crop_follows_content() -> None:
    """Sans visage, on rogne là où il n'y a rien (ex. : livre à gauche, vide à droite)."""
    photo = _photo(1600, 900)
    photo.content_cols = [1.0 / 40] * 40 + [0.0] * 24  # contenu dans les 5/8 gauche
    crop = compute_crop(photo, target_ratio=1600 / 900 * 0.85, max_crop_ratio=0.15)
    assert crop.x < 0.01


def test_chronological_sort(tmp_path) -> None:
    """Les photos sont triées par date de prise de vue EXIF, pas par nom."""
    dates = {"a.jpg": "2026:01:03 10:00:00", "b.jpg": "2026:01:01 10:00:00",
             "c.jpg": "2026:01:02 10:00:00"}
    for name, date in dates.items():
        exif = Image.Exif()
        exif.get_ifd(0x8769)[36867] = date
        Image.new("RGB", (40, 30)).save(tmp_path / name, exif=exif)
    photos = analyze_all(sorted(tmp_path.iterdir()), detect_saliency=False)
    assert [p.path.name for p in sort_chronologically(photos)] == ["b.jpg", "c.jpg", "a.jpg"]


def test_exif_rotation_is_applied(tmp_path) -> None:
    """Une photo stockée en paysage avec la balise « tourner de 90° » est portrait."""
    exif = Image.Exif()
    exif[274] = 6
    path = tmp_path / "r.jpg"
    Image.new("RGB", (400, 300)).save(path, exif=exif)
    info = analyze_all([path])[0]
    assert (info.width_px, info.height_px) == (300, 400)
    assert info.orientation is Orientation.PORTRAIT


def test_unreadable_photo_names_the_file(tmp_path) -> None:
    """Une image corrompue donne un message clair qui nomme le fichier."""
    path = tmp_path / "abime.jpg"
    path.write_bytes(b"pas une image")
    with pytest.raises(ValueError, match="abime.jpg"):
        analyze_all([path])
