"""Tests du rendu PDF (`journal.render.pdf`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from journal.config import load_theme_config
from journal.imaging.analyze import analyze_all
from journal.layout.engine import build_page_layout
from journal.models import Activity
from journal.render.pdf import PdfRenderer

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_activity(tmp_path: Path, n: int, name: str = "act") -> Activity:
    photos_dir = tmp_path / name / "photos"
    photos_dir.mkdir(parents=True)
    paths = []
    for i in range(n):
        p = photos_dir / f"p{i}.jpg"
        Image.new("RGB", (1200, 800), (100 + i * 10 % 150, 140, 180)).save(p)
        paths.append(p)
    return Activity(
        title="Titre", description="Une description.", photo_paths=paths, source_dir=tmp_path / name
    )


def _theme():
    return load_theme_config(_REPO_ROOT / "config" / "theme.toml")


def _config():
    from journal.config import load_config

    return load_config(_REPO_ROOT / "config")


def test_pdf_is_created(tmp_path) -> None:
    """Le rendu écrit bien un fichier PDF non vide."""
    activity = _make_activity(tmp_path, 9)
    photos = analyze_all(activity.photo_paths, detect_saliency=False)
    layout = build_page_layout(activity, photos, _config())
    out = tmp_path / "out.pdf"
    PdfRenderer(_theme()).render([layout], out)
    assert out.is_file()
    assert out.stat().st_size > 0
    assert out.read_bytes().startswith(b"%PDF")


def test_multipage_journal_has_numbered_pages(tmp_path) -> None:
    """Plusieurs activités produisent un PDF multi-pages numéroté en bas au centre."""
    config = _config()
    pages = []
    for idx, (name, n) in enumerate([("a", 6), ("b", 9), ("c", 12)]):
        activity = _make_activity(tmp_path, n, name=name)
        photos = analyze_all(activity.photo_paths, detect_saliency=False)
        pages.append(build_page_layout(activity, photos, config))

    out = tmp_path / "journal.pdf"
    PdfRenderer(_theme(), footer=config.page.footer).render(pages, out)

    # Vérifie le nombre de pages et la numérotation centrée via PyMuPDF (optionnel).
    fitz = pytest.importorskip("fitz")
    doc = fitz.open(out)
    assert doc.page_count == 3
    for i in range(doc.page_count):
        page = doc[i]
        footer = [
            (s["text"], (s["bbox"][0] + s["bbox"][2]) / 2)
            for b in page.get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
            if s["bbox"][1] > page.rect.height * 0.9
        ]
        assert footer == [(str(i + 1), page.rect.width / 2)] or (
            footer and footer[0][0] == str(i + 1)
            and abs(footer[0][1] - page.rect.width / 2) < 1.0
        )
