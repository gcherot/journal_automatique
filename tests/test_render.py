"""Tests du rendu PDF (`journal.render.pdf`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from journal.config import load_theme_config
from journal.imaging.analyze import analyze_all
from journal.layout.engine import build_cover_layout, build_page_layout
from journal.models import Activity, Cover
from journal.render.pdf import PdfRenderer
from journal.render.pptx import PptxRenderer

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


def test_pptx_matches_layout(tmp_path) -> None:
    """Le .pptx contient une diapo par page, avec photos aux positions du layout."""
    pptx = pytest.importorskip("pptx")
    config = _config()
    activity = _make_activity(tmp_path, 9)
    photos = analyze_all(activity.photo_paths, detect_saliency=False)
    layout = build_page_layout(activity, photos, config)

    out = tmp_path / "out.pptx"
    PptxRenderer(_theme(), footer=config.page.footer).render([layout], out)
    assert out.is_file() and out.stat().st_size > 0

    prs = pptx.Presentation(str(out))
    assert len(prs.slides) == 1
    slide = prs.slides[0]
    pictures = [s for s in slide.shapes if s.shape_type == 13]  # PICTURE
    assert len(pictures) == len(layout.photos)

    # Les positions/tailles des images correspondent au layout (en mm).
    emu = 36000.0
    layout_rects = sorted(
        (round(p.rect_mm.x, 1), round(p.rect_mm.y, 1)) for p in layout.photos
    )
    pptx_rects = sorted(
        (round(s.left / emu, 1), round(s.top / emu, 1)) for s in pictures
    )
    assert layout_rects == pptx_rects

    texts = " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)
    assert "Titre" in texts and "description" in texts


def test_cover_page_is_unnumbered(tmp_path) -> None:
    """La couverture n'est pas numérotée ; la première activité devient la page 1."""
    config = _config()
    # Couverture (10 photos) + 1 activité.
    cphotos_dir = tmp_path / "cov" / "photos"
    cphotos_dir.mkdir(parents=True)
    cpaths = []
    for i in range(10):
        p = cphotos_dir / f"c{i}.jpg"
        Image.new("RGB", (1200, 800), (200, 180, 120)).save(p)
        cpaths.append(p)
    cover = Cover(
        title="JOURNAL", photo_paths=cpaths, source_dir=tmp_path / "cov",
        subtitle="Sous-titre", number="4",
    )
    cphotos = analyze_all(cover.photo_paths, detect_saliency=False)
    cover_page = build_cover_layout(cover, cphotos, config)
    assert cover_page.numbered is False

    activity = _make_activity(tmp_path, 6, name="act")
    aphotos = analyze_all(activity.photo_paths, detect_saliency=False)
    act_page = build_page_layout(activity, aphotos, config)

    out = tmp_path / "journal.pdf"
    PdfRenderer(_theme(), footer=config.page.footer).render([cover_page, act_page], out)

    fitz = pytest.importorskip("fitz")
    doc = fitz.open(out)
    assert doc.page_count == 2

    def footer_texts(page):
        return [
            s["text"]
            for b in page.get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
            if s["bbox"][1] > page.rect.height * 0.9
        ]

    assert footer_texts(doc[0]) == []  # couverture sans numéro
    assert footer_texts(doc[1]) == ["1"]  # première activité = page 1


def test_cover_avatar_and_logo(tmp_path) -> None:
    """L'avatar du bandeau est un cercle ; le logo est contenu (non rogné)."""
    config = _config()
    photos_dir = tmp_path / "cov" / "photos"
    photos_dir.mkdir(parents=True)
    cpaths = []
    for i in range(8):
        p = photos_dir / f"c{i}.jpg"
        Image.new("RGB", (1200, 800), (200, 180, 120)).save(p)
        cpaths.append(p)
    avatar = tmp_path / "cov" / "celeste.jpg"
    Image.new("RGB", (600, 800), (180, 160, 140)).save(avatar)
    logo = tmp_path / "cov" / "logo.png"
    Image.new("RGBA", (300, 280), (255, 255, 255, 0)).save(logo)

    cover = Cover(
        title="JOURNAL", photo_paths=cpaths, source_dir=tmp_path / "cov",
        number="4", round_photo=avatar, logo=logo,
    )
    cphotos = analyze_all(cover.photo_paths, detect_saliency=False)
    round_info = analyze_all([avatar], detect_saliency=False)[0]
    page = build_cover_layout(cover, cphotos, config, round_info)

    circles = [p for p in page.photos if p.circle]
    contains = [p for p in page.photos if p.contain]
    assert len(circles) == 1 and circles[0].path == avatar
    assert len(contains) == 1 and contains[0].path == logo

    out = tmp_path / "cover.pdf"
    PdfRenderer(_theme(), footer=config.page.footer).render([page], out)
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
