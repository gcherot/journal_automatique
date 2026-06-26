"""Tests du rendu PDF (`journal.render.pdf`)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from journal.config import load_theme_config
from journal.imaging.analyze import analyze_all
from journal.layout.engine import build_page_layout
from journal.models import Activity
from journal.render.pdf import PdfRenderer

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_activity(tmp_path: Path, n: int) -> Activity:
    photos_dir = tmp_path / "photos"
    photos_dir.mkdir()
    paths = []
    for i in range(n):
        p = photos_dir / f"p{i}.jpg"
        Image.new("RGB", (1200, 800), (100 + i * 10 % 150, 140, 180)).save(p)
        paths.append(p)
    return Activity(title="Titre", description="Une description.", photo_paths=paths, source_dir=tmp_path)


def _theme():
    return load_theme_config(_REPO_ROOT / "config" / "theme.toml")


def _config():
    from journal.config import load_config

    return load_config(_REPO_ROOT / "config")


def test_pdf_is_created(tmp_path) -> None:
    """Le rendu écrit bien un fichier PDF non vide."""
    activity = _make_activity(tmp_path, 9)
    photos = analyze_all(activity.photo_paths, detect_saliency=False)
    from journal.layout.template import load_templates

    layout = build_page_layout(
        activity, photos, _config(), load_templates(_REPO_ROOT / "templates")
    )
    out = tmp_path / "out.pdf"
    PdfRenderer(_theme()).render([layout], out)
    assert out.is_file()
    assert out.stat().st_size > 0
    assert out.read_bytes().startswith(b"%PDF")
