"""Mesure de texte partagée entre le moteur de layout et le rendu.

Le découpage en lignes (retour à la ligne par mots) et le calcul de hauteur sont
factorisés ici, pour que la hauteur estimée par le layout corresponde **exactement**
à ce que dessine le rendu (mêmes polices, même largeur). Cela évite les écarts qui
créaient un espace trop grand sous les blocs de texte.
"""

from __future__ import annotations

from reportlab.pdfbase import pdfmetrics

#: Points par millimètre.
MM = 72.0 / 25.4
#: Interligne par défaut (multiple de la taille de police).
LEADING = 1.3


def wrap_text(text: str, font: str, size: float, max_width_pt: float) -> list[str]:
    """Découpe ``text`` en lignes tenant dans ``max_width_pt`` (par mots)."""
    lines: list[str] = []
    for paragraph in text.splitlines() or [text]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        # Un « mot » plus large que la colonne (adresse web…) est coupé en morceaux.
        pieces: list[str] = []
        for word in words:
            pieces += _split_long_word(word, font, size, max_width_pt)
        current = pieces[0]
        for word in pieces[1:]:
            trial = f"{current} {word}"
            if pdfmetrics.stringWidth(trial, font, size) <= max_width_pt:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _split_long_word(word: str, font: str, size: float, max_width_pt: float) -> list[str]:
    """Coupe ``word`` en morceaux tenant chacun dans ``max_width_pt``."""
    if pdfmetrics.stringWidth(word, font, size) <= max_width_pt:
        return [word]
    pieces, current = [], ""
    for ch in word:
        if current and pdfmetrics.stringWidth(current + ch, font, size) > max_width_pt:
            pieces.append(current)
            current = ch
        else:
            current += ch
    return pieces + [current]


def text_width_mm(text: str, font: str, size_pt: float) -> float:
    """Largeur (mm) de la ligne la plus longue de ``text``, sans retour à la ligne."""
    return max((pdfmetrics.stringWidth(line, font, size_pt) for line in
                (text.splitlines() or [text])), default=0.0) / MM


def text_height_mm(
    text: str, font: str, size_pt: float, max_width_mm: float, leading: float = LEADING
) -> float:
    """Hauteur (mm) qu'occupera ``text`` une fois renvoyé à la ligne dans la largeur.

    Mesure du haut de la première ligne au bas de la dernière : ``(n-1)`` interlignes
    plus une hauteur de ligne (la dernière ligne n'ajoute pas d'interligne en
    dessous), ce qui colle au rendu sans laisser de blanc superflu.
    """
    if not text:
        return 0.0
    n = len(wrap_text(text, font, size_pt, max_width_mm * MM))
    return ((n - 1) * leading + 1.0) * size_pt / MM
