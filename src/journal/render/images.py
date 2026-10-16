"""Préparation des images pour les rendus (PDF et PowerPoint).

Les deux rendus partagent ce module pour que le PowerPoint ressemble exactement au
PDF :

- orientation EXIF appliquée (photo tablette prise en portrait) ;
- recadrage du layout appliqué (ou laissé à PowerPoint, cf. ``apply_crop``) ;
- **réduction à la résolution d'impression** (300 dpi par défaut) : une photo de
  tablette fait 12 Mpx alors qu'une case de 8 cm n'en demande qu'environ 1. Sans
  cette étape, une seule page pesait plus de 80 Mo.
"""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageDraw, ImageOps

from journal.models import PlacedPhoto

#: Résolution d'impression visée (points par pouce).
PRINT_DPI = 300
#: Qualité JPEG des photos intégrées (85 : invisible à l'impression, fichiers légers).
JPEG_QUALITY = 85
_MM_PER_INCH = 25.4


def open_oriented(path) -> Image.Image:
    """Ouvre une image et applique son orientation EXIF."""
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "RGBA"):
        # P, LA, CMYK, 16 bits… → RGB(A) ; on garde la transparence si elle existe.
        has_alpha = img.mode in ("LA", "PA") or "transparency" in img.info
        img = img.convert("RGBA" if has_alpha else "RGB")
    return img


def prepare(photo: PlacedPhoto, apply_crop: bool = True, dpi: int = PRINT_DPI) -> Image.Image:
    """Image prête à intégrer : orientée, recadrée, réduite, rognée en cercle si besoin.

    Args:
        photo: Photo placée (chemin, case en mm, recadrage).
        apply_crop: Si faux, l'image entière est renvoyée (réduite en conséquence) ;
            le recadrage sera appliqué par le logiciel de rendu (PowerPoint), ce qui
            permet à l'utilisateur de le **réajuster à la main**.
        dpi: Résolution d'impression visée.
    """
    img = open_oriented(photo.path)
    crop = photo.crop
    w_px, h_px = img.size

    if apply_crop and (crop.x, crop.y, crop.w, crop.h) != (0.0, 0.0, 1.0, 1.0):
        img = img.crop((
            round(crop.x * w_px),
            round(crop.y * h_px),
            round((crop.x + crop.w) * w_px),
            round((crop.y + crop.h) * h_px),
        ))
        visible_w = img.size[0]
    else:
        visible_w = w_px * (crop.w if crop.w > 0 else 1.0)

    # Facteur de réduction : la partie visible doit faire ~``dpi`` sur la largeur de
    # la case. Jamais d'agrandissement (inutile et plus lourd).
    needed_px = photo.rect_mm.w / _MM_PER_INCH * dpi
    scale = min(1.0, needed_px / visible_w) if visible_w > 0 else 1.0
    if scale < 1.0:
        new_size = (max(1, round(img.size[0] * scale)), max(1, round(img.size[1] * scale)))
        img = img.resize(new_size, Image.LANCZOS)

    if photo.circle:
        img = img.convert("RGBA")
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, img.size[0] - 1, img.size[1] - 1), fill=255)
        img.putalpha(mask)
    return img


def to_stream(img: Image.Image) -> BytesIO:
    """Encode l'image : PNG si elle a de la transparence, JPEG sinon."""
    stream = BytesIO()
    if img.mode == "RGBA":
        img.save(stream, format="PNG", optimize=True)
    else:
        img.convert("RGB").save(stream, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    stream.seek(0)
    return stream
