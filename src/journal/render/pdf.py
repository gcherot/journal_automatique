"""Rendu PDF imprimable via ReportLab.

Dessine chaque :class:`~journal.models.PageLayout` sur une page A4 :
- les panneaux de fond (encadré beige de l'en-tête) ;
- les textes selon leur rôle (domaine, compétences, classe, période, accroche,
  description) avec la police, la taille, la couleur et l'alignement du thème ;
- les photos de la mosaïque, dans leur rectangle, sans déformation.

Conventions : le layout est en millimètres, origine en haut à gauche ; ReportLab
travaille en points, origine en bas à gauche. Les helpers font la conversion.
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

from journal.config import FooterConfig, ThemeConfig
from journal.models import PageLayout, Panel, PlacedPhoto, TextBlock
from journal.render.base import Renderer

_FALLBACK_BOLD = "Helvetica-Bold"
_FALLBACK_BODY = "Helvetica"

#: Rôles rendus en gras.
_BOLD_ROLES = {"domaine", "title", "cover_title", "cover_number", "cover_summary"}
#: Interligne (multiple de la taille de police).
_LEADING = 1.3
#: Espacement vertical (mm) entre l'accroche et la description.
_INTRO_GAP_MM = 2.0


class PdfRenderer(Renderer):
    """Moteur de rendu PDF (ReportLab)."""

    def __init__(
        self,
        theme: ThemeConfig,
        fonts_dir: Path | None = None,
        footer: FooterConfig | None = None,
    ) -> None:
        super().__init__(theme)
        self._fonts_dir = fonts_dir
        self._footer = footer
        self._bold_font = _FALLBACK_BOLD
        self._body_font = _FALLBACK_BODY
        self._register_fonts()

    # -- API publique ----------------------------------------------------- #
    def render(self, pages: list[PageLayout], out_path: Path, first_number: int = 1) -> Path:
        """Écrit les pages dans un PDF unique (multi-pages) et renvoie son chemin.

        Args:
            pages: Pages à dessiner, dans l'ordre du journal.
            out_path: Chemin du PDF de sortie.
            first_number: Numéro affiché sur la première page (défaut : 1).
        """
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if pages:
            page_size = (pages[0].width_mm * mm, pages[0].height_mm * mm)
        else:
            page_size = (210 * mm, 297 * mm)

        c = canvas.Canvas(str(out_path), pagesize=page_size)
        number = first_number
        for page in pages:
            self._draw_background(c, page)
            for panel in page.panels:
                self._draw_panel(c, panel, page)
            self._draw_texts(c, page)
            for photo in page.photos:
                self._draw_photo(c, photo, page)
            if page.numbered:
                self._draw_page_number(c, page, number)
                number += 1
            c.showPage()
        c.save()
        return out_path

    def _draw_page_number(self, c: canvas.Canvas, page: PageLayout, number: int) -> None:
        """Dessine le numéro de page, centré en bas de page."""
        if self._footer is None or not self._footer.show_page_number:
            return
        size = self.theme.size("page_number", 10.0)
        c.setFont(self._body_font, size)
        c.setFillColor(HexColor(self.theme.colors.get("page_number", "#888888")))
        x = page.width_mm * mm / 2.0
        y = self._footer.margin_bottom_mm * mm
        c.drawCentredString(x, y, str(number))

    # -- Fonds ------------------------------------------------------------ #
    def _draw_background(self, c: canvas.Canvas, page: PageLayout) -> None:
        color = self.theme.colors.get("background")
        if not color:
            return
        c.setFillColor(HexColor(color))
        c.rect(0, 0, page.width_mm * mm, page.height_mm * mm, stroke=0, fill=1)

    def _draw_panel(self, c: canvas.Canvas, panel: Panel, page: PageLayout) -> None:
        """Dessine un rectangle de fond (encadré, bandeau ou filet)."""
        rect = panel.rect_mm
        x = rect.x * mm
        y = page.height_mm * mm - (rect.y + rect.h) * mm
        radius = panel.radius_mm * mm
        c.setFillColor(HexColor(self.theme.colors.get(panel.color, "#EEEEEE")))
        if panel.border:
            c.setStrokeColor(HexColor(self.theme.colors.get("competences", "#999999")))
            c.setLineWidth(0.6)
        c.roundRect(
            x, y, rect.w * mm, rect.h * mm, radius, stroke=1 if panel.border else 0, fill=1
        )

    # -- Textes ----------------------------------------------------------- #
    def _draw_texts(self, c: canvas.Canvas, page: PageLayout) -> None:
        """Dessine les en-têtes à leur position, puis empile l'accroche + description."""
        intro: list[TextBlock] = []
        for block in page.texts:
            if block.role in ("title", "description"):
                intro.append(block)
            else:
                self._draw_block(c, block, page, block.rect_mm.y)

        # Colonne de texte : accroche (gras) puis description, empilées.
        if intro:
            y_cursor = intro[0].rect_mm.y
            for block in intro:
                y_cursor = self._draw_block(c, block, page, y_cursor)
                y_cursor += _INTRO_GAP_MM

    def _draw_block(
        self, c: canvas.Canvas, block: TextBlock, page: PageLayout, y_top_mm: float
    ) -> float:
        """Dessine un bloc de texte ; renvoie l'ordonnée (mm) sous la dernière ligne."""
        font = self._bold_font if block.role in _BOLD_ROLES else self._body_font
        size = self.theme.size(block.role)
        color = self.theme.colors.get(block.role, "#000000")
        leading_mm = (size * _LEADING) / mm

        c.setFont(font, size)
        c.setFillColor(HexColor(color))

        width_pt = block.rect_mm.w * mm if block.rect_mm.w > 0 else None
        lines = (
            _wrap_text(block.text, font, size, width_pt) if width_pt else [block.text]
        )

        x_pt = block.rect_mm.x * mm
        baseline = page.height_mm * mm - y_top_mm * mm - size
        for line in lines:
            if block.align == "right":
                c.drawRightString(x_pt, baseline, line)
            elif block.align == "center":
                c.drawCentredString(x_pt, baseline, line)
            else:
                c.drawString(x_pt, baseline, line)
            baseline -= size * _LEADING

        return y_top_mm + len(lines) * leading_mm

    # -- Photos ----------------------------------------------------------- #
    def _draw_photo(self, c: canvas.Canvas, photo: PlacedPhoto, page: PageLayout) -> None:
        """Dessine une photo (éventuellement recadrée) dans son rectangle."""
        image = self._load_cropped(photo)

        x = photo.rect_mm.x * mm
        w = photo.rect_mm.w * mm
        h = photo.rect_mm.h * mm
        y = page.height_mm * mm - (photo.rect_mm.y + photo.rect_mm.h) * mm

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
            box = (
                round(crop.x * w_px),
                round(crop.y * h_px),
                round((crop.x + crop.w) * w_px),
                round((crop.y + crop.h) * h_px),
            )
            img = img.crop(box)
        return img

    def _register_fonts(self) -> None:
        """Enregistre les TTF de ``assets/fonts`` si présentes, sinon garde le repli."""
        if not self._fonts_dir or not self._fonts_dir.is_dir():
            return
        self._bold_font = self._try_register(self.theme.title_family) or _FALLBACK_BOLD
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
