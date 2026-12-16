"""Export PowerPoint éditable via python-pptx.

Reprend le **même** :class:`~journal.models.PageLayout` que le rendu PDF, mais
produit une présentation (.pptx) où chaque photo, bloc de texte et fond est un objet
**déplaçable** dans PowerPoint — pratique pour ajuster légèrement la composition à la
main.

Conventions : le layout est en millimètres (origine haut-gauche) ; python-pptx
utilise des EMU, fournis par ``pptx.util.Mm``. L'origine PowerPoint est aussi en haut
à gauche, donc pas d'inversion verticale (contrairement au PDF).

Les images sont préparées par :mod:`journal.render.images`, comme pour le PDF
(orientation EXIF, réduction à 300 dpi). Pour les photos de la mosaïque, le
recadrage est confié à PowerPoint : l'image entière est intégrée, et l'outil
« Rogner » permet de réajuster le cadrage à la main.
"""

from __future__ import annotations

from pathlib import Path

from journal.config import FooterConfig, ThemeConfig
from journal.models import PageLayout, Panel, PlacedPhoto, TextBlock
from journal.render import images
from journal.render.base import Renderer

#: Rôles rendus en gras.
_BOLD_ROLES = {"domaine", "title", "cover_summary", "cover_title", "cover_number"}
#: Rôles utilisant la police d'affichage (grand titre de couverture).
_DISPLAY_ROLES = {"cover_title", "cover_number"}
#: Police sans-serif sûre (présente sur tous les postes) pour le texte courant.
_DEFAULT_SANS = "Arial"
#: Largeurs (mm) par défaut des boîtes de texte centrées / alignées à droite.
_RIGHT_BOX_W_MM = 80.0
_CENTER_BOX_W_MM = 130.0
#: Textes d'en-tête placés au plus juste par le layout, et marge (mm) ajoutée à leur
#: boîte (moins de la moitié de l'écart minimal entre deux textes voisins).
_FITTED_ROLES = {"classe", "periode", "cover_masthead"}
_FIT_SLACK_MM = 2.0
#: Hauteur (mm) des boîtes de texte (généreuse ; les boîtes sont transparentes).
_LINE_BOX_H_MM = 12.0
_WRAP_BOX_H_MM = 45.0
_INTRO_BOX_H_MM = 150.0


class PptxRenderer(Renderer):
    """Moteur d'export PowerPoint (python-pptx)."""

    def __init__(self, theme: ThemeConfig, footer: FooterConfig | None = None) -> None:
        super().__init__(theme)
        self._footer = footer

    def render(self, pages: list[PageLayout], out_path: Path) -> Path:
        """Écrit les pages dans un fichier .pptx (une diapo par page) et le renvoie."""
        try:
            from pptx import Presentation
            from pptx.dml.color import RGBColor
            from pptx.enum.shapes import MSO_SHAPE
            from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
            from pptx.util import Mm, Pt
        except ImportError as exc:  # pragma: no cover - dépend de l'environnement
            raise ImportError(
                "python-pptx n'est pas installé. Installez-le avec :\n"
                "    pip install python-pptx"
            ) from exc

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        prs = Presentation()
        prs.slide_width = Mm(pages[0].width_mm if pages else 210)
        prs.slide_height = Mm(pages[0].height_mm if pages else 297)
        blank = prs.slide_layouts[6]

        align_map = {"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER}

        def rgb(color_key: str, default: str = "000000") -> RGBColor:
            hexv = self.theme.colors.get(color_key, default).lstrip("#")
            return RGBColor.from_string(hexv)

        def font_name(role: str) -> str:
            return self.theme.display_family if role in _DISPLAY_ROLES else _DEFAULT_SANS

        def add_panel(slide, panel: Panel) -> None:
            r = panel.rect_mm
            shape_kind = MSO_SHAPE.ROUNDED_RECTANGLE if panel.radius_mm > 0 else MSO_SHAPE.RECTANGLE
            shape = slide.shapes.add_shape(shape_kind, Mm(r.x), Mm(r.y), Mm(r.w), Mm(r.h))
            shape.fill.solid()
            shape.fill.fore_color.rgb = rgb(panel.color, "EEEEEE")
            if panel.border:
                shape.line.color.rgb = rgb("competences", "999999")
                shape.line.width = Pt(0.6)
            else:
                shape.line.fill.background()
            shape.shadow.inherit = False

        def style_run(run, role: str, size_pt: float | None = None) -> None:
            run.font.size = Pt(size_pt or self.theme.size(role))
            run.font.name = font_name(role)
            run.font.bold = role in _BOLD_ROLES
            run.font.color.rgb = rgb(role)

        def new_textbox(x_mm, y_mm, w_mm, h_mm):
            box = slide.shapes.add_textbox(Mm(x_mm), Mm(y_mm), Mm(w_mm), Mm(h_mm))
            tf = box.text_frame
            tf.word_wrap = True
            tf.vertical_anchor = MSO_ANCHOR.TOP
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            return tf

        def add_simple_text(block: TextBlock) -> None:
            r = block.rect_mm
            # Une boîte mesurée au plus juste (en-tête) reçoit une petite marge, pour
            # que PowerPoint ne coupe pas une ligne qui tient pile ; elle reste bien
            # inférieure à l'écart entre deux textes voisins (pas de chevauchement).
            slack = _FIT_SLACK_MM if block.role in _FITTED_ROLES and r.w > 0 else 0.0
            if block.align == "right":
                w = r.w + slack if r.w > 0 else _RIGHT_BOX_W_MM
                x = r.x - w
            elif block.align == "center":
                w = r.w + 2 * slack if r.w > 0 else _CENTER_BOX_W_MM
                x = r.x - w / 2.0
            else:
                w = r.w + slack if r.w > 0 else 80.0
                x = r.x
            h = _WRAP_BOX_H_MM if block.role in ("competences", "cover_summary") else _LINE_BOX_H_MM
            tf = new_textbox(x, r.y, w, h)
            para = tf.paragraphs[0]
            para.alignment = align_map.get(block.align, PP_ALIGN.LEFT)
            for j, line in enumerate(block.text.splitlines() or [block.text]):
                p = para if j == 0 else tf.add_paragraph()
                p.alignment = align_map.get(block.align, PP_ALIGN.LEFT)
                run = p.add_run()
                run.text = line
                style_run(run, block.role, block.size_pt)

        def add_intro(title_block: TextBlock | None, desc_block: TextBlock | None) -> None:
            anchor = title_block or desc_block
            if anchor is None:
                return
            r = anchor.rect_mm
            tf = new_textbox(r.x, r.y, r.w, _INTRO_BOX_H_MM)
            first = True
            for block in (title_block, desc_block):
                if block is None:
                    continue
                for line in block.text.splitlines() or [block.text]:
                    p = tf.paragraphs[0] if first else tf.add_paragraph()
                    first = False
                    p.alignment = PP_ALIGN.LEFT
                    if block.role == "description" and p is not tf.paragraphs[0]:
                        p.space_before = Pt(4)
                    run = p.add_run()
                    run.text = line
                    style_run(run, block.role)

        def add_cover_title(title_block: TextBlock, number_block: TextBlock | None) -> None:
            r = title_block.rect_mm
            tf = new_textbox(r.x, r.y, max(r.w, 1.0), _LINE_BOX_H_MM + 8)
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT
            run = p.add_run()
            run.text = title_block.text
            style_run(run, title_block.role)
            if number_block is not None:
                gap = p.add_run()
                gap.text = "  "
                style_run(gap, number_block.role)
                num = p.add_run()
                num.text = number_block.text
                style_run(num, number_block.role)

        def add_photo(photo: PlacedPhoto) -> None:
            r = photo.rect_mm
            if photo.contain:
                # Logo : contenu (non rogné), centré dans sa case.
                image = images.prepare(photo)
                draw = _contain(r.w, r.h, image.size)
                slide.shapes.add_picture(
                    images.to_stream(image),
                    Mm(r.x + draw[0]), Mm(r.y + draw[1]), Mm(draw[2]), Mm(draw[3]),
                )
                return
            if photo.circle:
                # Avatar : déjà rogné en cercle (PNG transparent).
                stream = images.to_stream(images.prepare(photo))
                slide.shapes.add_picture(stream, Mm(r.x), Mm(r.y), Mm(r.w), Mm(r.h))
                return
            # Photo de mosaïque : on intègre la photo ENTIÈRE et on laisse PowerPoint
            # appliquer le recadrage. Le rendu est identique au PDF, mais l'outil
            # « Rogner » de PowerPoint permet de déplacer le cadrage à la main.
            stream = images.to_stream(images.prepare(photo, apply_crop=False))
            pic = slide.shapes.add_picture(stream, Mm(r.x), Mm(r.y), Mm(r.w), Mm(r.h))
            c = photo.crop
            pic.crop_left = c.x
            pic.crop_top = c.y
            pic.crop_right = max(0.0, 1.0 - (c.x + c.w))
            pic.crop_bottom = max(0.0, 1.0 - (c.y + c.h))

        def add_page_number(number: int) -> None:
            if self._footer is None or not self._footer.show_page_number:
                return
            size = self.theme.size("page_number", 10.0)
            y = page.height_mm - self._footer.margin_bottom_mm - size / 2.834646
            tf = new_textbox(0, y, page.width_mm, _LINE_BOX_H_MM)
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            run = p.add_run()
            run.text = str(number)
            run.font.size = Pt(size)
            run.font.name = _DEFAULT_SANS
            run.font.color.rgb = rgb("page_number", "888888")

        number = 1
        for page in pages:
            slide = prs.slides.add_slide(blank)
            for panel in page.panels:
                add_panel(slide, panel)
            for photo in page.photos:
                add_photo(photo)

            intro_title = intro_desc = cover_title = cover_number = None
            for block in page.texts:
                if block.role == "title":
                    intro_title = block
                elif block.role == "description":
                    intro_desc = block
                elif block.role == "cover_title":
                    cover_title = block
                elif block.role == "cover_number":
                    cover_number = block
                else:
                    add_simple_text(block)
            add_intro(intro_title, intro_desc)
            if cover_title is not None:
                add_cover_title(cover_title, cover_number)

            if page.numbered:
                add_page_number(number)
                number += 1

        prs.save(str(out_path))
        return out_path


def _contain(
    box_w_mm: float, box_h_mm: float, size_px: tuple[int, int]
) -> tuple[float, float, float, float]:
    """Taille/position (mm) d'une image *contenue* dans une boîte, centrée."""
    iw, ih = size_px
    if iw <= 0 or ih <= 0:
        return 0.0, 0.0, box_w_mm, box_h_mm
    scale = min(box_w_mm / iw, box_h_mm / ih)
    draw_w, draw_h = iw * scale, ih * scale
    return (box_w_mm - draw_w) / 2.0, (box_h_mm - draw_h) / 2.0, draw_w, draw_h
