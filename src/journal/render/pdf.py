"""Rendu PDF imprimable via ReportLab.

Dessine chaque :class:`~journal.models.PageLayout` sur une page A4 : titre et
description aux zones fixes, puis chaque photo dans son rectangle en appliquant le
recadrage (:class:`~journal.models.CropBox`) et le thème (polices, couleurs, liseré).

Conventions : le layout est en millimètres avec l'origine en haut à gauche ;
ReportLab travaille en points avec l'origine en bas à gauche. Les helpers ci-dessous
font la conversion.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from journal.config import ThemeConfig
from journal.models import PageLayout, PlacedPhoto, TextBlock
from journal.render.base import Renderer

#: Polices ReportLab intégrées utilisées en repli si aucune TTF n'est fournie.
_FALLBACK_TITLE = "Helvetica-Bold"
_FALLBACK_BODY = "Helvetica"


class PdfRenderer(Renderer):
    """Moteur de rendu PDF (ReportLab)."""

    def __init__(self, theme: ThemeConfig, fonts_dir: Path | None = None) -> None:
        super().__init__(theme)
        self._fonts_dir = fonts_dir
        self._title_font = _FALLBACK_TITLE
        self._body_font = _FALLBACK_BODY
        self._register_fonts()

    # -- API publique ----------------------------------------------------- #
    def render(self, pages: list[PageLayout], out_path: Path) -> Path:
        """Écrit les pages dans un PDF unique et renvoie son chemin."""
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if pages:
            page_size = (pages[0].width_mm * mm, pages[0].height_mm * mm)
        else:
            page_size = (210 * mm, 297 * mm)

        c = canvas.Canvas(str(out_path), pagesize=page_size)
        for page in pages:
            self._draw_background(c, page)
            for text in page.texts:
                self._draw_text(c, text, page)
            for photo in page.photos:
                self._draw_photo(c, photo, page)
            c.showPage()
        c.save()
        return out_path

    # -- Helpers de dessin ------------------------------------------------ #
    def _draw_background(self, c: canvas.Canvas, page: PageLayout) -> None:
        color = self.theme.colors.get("background")
        if not color:
            return
        c.setFillColor(HexColor(color))
        c.rect(0, 0, page.width_mm * mm, page.height_mm * mm, stroke=0, fill=1)

    def _draw_text(self, c: canvas.Canvas, block: TextBlock, page: PageLayout) -> None:
        """Dessine un bloc de texte (titre ou description) dans son rectangle."""
        is_title = block.role == "title"
        font = self._title_font if is_title else self._body_font
        size = self.theme.title_pt if is_title else self.theme.description_pt
        color = self.theme.colors.get("title" if is_title else "description", "#000000")

        c.setFont(font, size)
        c.setFillColor(HexColor(color))

        line_height = size * 1.25
        max_width = block.rect_mm.w * mm
        lines = _wrap_text(block.text, font, size, max_width)

        # Coordonnées : on part du haut du rectangle (origine ReportLab en bas).
        top_y = page.height_mm * mm - block.rect_mm.y * mm
        x = block.rect_mm.x * mm
        baseline = top_y - size
        for line in lines:
            c.drawString(x, baseline, line)
            baseline -= line_height

    def _draw_photo(self, c: canvas.Canvas, photo: PlacedPhoto, page: PageLayout) -> None:
        """Dessine une photo recadrée dans son rectangle millimétrique."""
        image = self._load_cropped(photo)

        x = photo.rect_mm.x * mm
        w = photo.rect_mm.w * mm
        h = photo.rect_mm.h * mm
        # Conversion origine haut-gauche → bas-gauche.
        y = page.height_mm * mm - (photo.rect_mm.y + photo.rect_mm.h) * mm

        # preserveAspectRatio=True : jamais de déformation ; le recadrage a déjà
        # rapproché le ratio de la cellule, le reliquat éventuel reste centré.
        c.drawImage(
            ImageReader(image),
            x,
            y,
            width=w,
            height=h,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )

        border_mm = self.theme.photo_border_mm
        if border_mm > 0:
            c.setStrokeColor(HexColor(self.theme.colors.get("photo_border", "#000000")))
            c.setLineWidth(border_mm * mm)
            c.rect(x, y, w, h, stroke=1, fill=0)

    # -- Utilitaires ------------------------------------------------------ #
    def _load_cropped(self, photo: PlacedPhoto) -> Image.Image:
        """Ouvre l'image, corrige l'EXIF et applique le recadrage en fractions."""
        img = Image.open(photo.path)
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")

        crop = photo.crop
        if (crop.x, crop.y, crop.w, crop.h) != (0.0, 0.0, 1.0, 1.0):
            w_px, h_px = img.size
            left = round(crop.x * w_px)
            upper = round(crop.y * h_px)
            right = round((crop.x + crop.w) * w_px)
            lower = round((crop.y + crop.h) * h_px)
            img = img.crop((left, upper, right, lower))
        return img

    def _register_fonts(self) -> None:
        """Enregistre les TTF de ``assets/fonts`` si présentes, sinon garde le repli."""
        if not self._fonts_dir or not self._fonts_dir.is_dir():
            return
        self._title_font = self._try_register(self.theme.title_family) or _FALLBACK_TITLE
        self._body_font = self._try_register(self.theme.body_family) or _FALLBACK_BODY

    def _try_register(self, family: str) -> str | None:
        """Tente d'enregistrer ``<family>.ttf``/``.otf`` ; renvoie le nom ou ``None``."""
        assert self._fonts_dir is not None
        for suffix in (".ttf", ".otf"):
            candidate = self._fonts_dir / f"{family}{suffix}"
            if candidate.is_file():
                try:
                    pdfmetrics.registerFont(TTFont(family, str(candidate)))
                    return family
                except Exception:
                    return None
        return None


def _wrap_text(text: str, font: str, size: float, max_width: float) -> list[str]:
    """Découpe ``text`` en lignes tenant dans ``max_width`` (points), par mots."""
    lines: list[str] = []
    for paragraph in text.splitlines() or [text]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            trial = f"{current} {word}"
            if pdfmetrics.stringWidth(trial, font, size) <= max_width:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines
