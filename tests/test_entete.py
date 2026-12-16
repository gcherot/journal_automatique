"""En-têtes : classe, période (et école sur la couverture) ne se chevauchent jamais.

Les boîtes sont mesurées comme au rendu PDF (:mod:`journal.textfit`) : découpage
en lignes à la largeur du bloc, puis largeur réelle de chaque ligne.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from journal import textfit
from journal.layout.engine import build_cover_layout, build_page_layout
from journal.models import Activity, Cover, TextBlock
from tests.conftest import make_photos

_HEADER_ROLES = ("classe", "periode", "cover_masthead")

CLASSES = ["", "PS", "Classe de TPS STP", "Classe de Petite et Moyenne Section",
           "Classe de Toute Petite Section, Petite Section et Moyenne Section réunies"]
PERIODES = ["", "Mai 2026", "Novembre décembre 2026", "Novembre - Décembre 2026",
            "Période 2 : de la rentrée de novembre aux vacances de Noël 2026"]
ECOLES = ["", "École Jules Ferry", "École maternelle Jean de La Fontaine",
          "École maternelle publique Jean de La Fontaine de Saint-Rémy-lès-Chevreuse"]


def _ink(block: TextBlock, theme) -> tuple[float, float, float, float, float]:
    """Encre réelle d'un bloc : (gauche, droite, haut, bas) en mm et taille (pt)."""
    font = "Helvetica"  # police de mesure des rôles d'en-tête (repli du rendu PDF)
    size = block.size_pt or theme.size(block.role)
    r = block.rect_mm
    lines = textfit.wrap_text(block.text, font, size, r.w * textfit.MM) if r.w > 0 \
        else [block.text]
    width = max(textfit.text_width_mm(line, font, size) for line in lines)
    assert width <= r.w + 1e-6, f"« {block.text} » dépasse de sa boîte"
    left = {"left": r.x, "center": r.x - width / 2, "right": r.x - width}[block.align]
    height = ((len(lines) - 1) * textfit.LEADING + 1.0) * size / textfit.MM
    return left, left + width, r.y, r.y + height, size


def _assert_no_overlap(blocks: list[TextBlock], theme, gap_mm: float = 1.0) -> list:
    inks = sorted((_ink(b, theme) for b in blocks), key=lambda i: i[0])
    for a, b in zip(inks, inks[1:]):
        assert a[1] + gap_mm <= b[0], f"textes trop proches : {a} / {b}"
    return inks


@pytest.mark.parametrize("classe", CLASSES)
@pytest.mark.parametrize("periode", PERIODES)
def test_activity_header_never_overlaps(config, classe, periode) -> None:
    act = Activity(title="Titre", description="", photo_paths=[], source_dir=Path("."),
                   domaine="Explorer le monde", competences="Observer.",
                   classe=classe, periode=periode)
    layout = build_page_layout(act, make_photos([(1600, 1200)] * 4), config)
    header = [t for t in layout.texts if t.role in ("classe", "periode")]
    inks = _assert_no_overlap(header, config.theme)
    h = config.page.header
    for left, right, _top, bottom, size in inks:
        assert left >= h.classe_x_mm - 1e-6 and right <= h.periode_x_mm + 1e-6
        assert size >= 10.5  # réduit un peu, jamais illisible
        assert bottom < config.page.photos.top_mm  # au-dessus des photos


def test_activity_header_reduces_before_wrapping(config) -> None:
    """Le cas signalé : « Classe de TPS STP » + « Novembre décembre 2026 »."""
    act = Activity(title="T", description="", photo_paths=[], source_dir=Path("."),
                   classe="Classe de TPS STP", periode="Novembre décembre 2026")
    layout = build_page_layout(act, make_photos([(1600, 1200)] * 3), config)
    blocks = {t.role: t for t in layout.texts if t.role in ("classe", "periode")}
    inks = _assert_no_overlap(list(blocks.values()), config.theme, gap_mm=5.0)
    # Un peu réduits, sur une seule ligne, à la même taille et la même ligne de base.
    assert blocks["classe"].size_pt == blocks["periode"].size_pt < config.theme.size("classe")
    assert blocks["classe"].rect_mm.y == blocks["periode"].rect_mm.y
    for _l, _r, top, bottom, size in inks:
        assert bottom - top == pytest.approx(size / textfit.MM)  # une ligne


def test_short_header_unchanged(config) -> None:
    act = Activity(title="T", description="", photo_paths=[], source_dir=Path("."),
                   classe="PS", periode="Mai 2026")
    layout = build_page_layout(act, make_photos([(1600, 1200)] * 3), config)
    for block in layout.texts:
        if block.role in ("classe", "periode"):
            assert block.size_pt is None and block.rect_mm.y == 18.0


@pytest.mark.parametrize("ecole", ECOLES)
@pytest.mark.parametrize("classe", CLASSES)
@pytest.mark.parametrize("periode", PERIODES)
def test_cover_masthead_never_overlaps(config, ecole, classe, periode) -> None:
    cover = Cover(title="JOURNAL DE CLASSE", photo_paths=[], source_dir=Path("."),
                  ecole=ecole, classe=classe, periode=periode)
    layout = build_cover_layout(cover, make_photos([(1600, 1200)] * 6), config)
    blocks = [t for t in layout.texts if t.role == "cover_masthead"]
    inks = _assert_no_overlap(blocks, config.theme)
    c = config.page.cover
    first_rule = min(c.rule_ys_mm)
    for left, right, _top, bottom, size in inks:
        assert left >= c.rules_x0_mm - 1e-6 and right <= c.rules_x1_mm + 1e-6
        assert size >= 8.0
        assert bottom <= first_rule - 1.0  # bien au-dessus du premier filet
        assert _top >= 12.0  # marge du haut de la page


def _long(n: int) -> str:
    """Texte réaliste d'environ ``n`` caractères (mots de longueur variée)."""
    words = ("Classe de toute petite section petite section et moyenne section de "
             "l'école maternelle publique Jean de La Fontaine réunies").split()
    out, k = "", 0
    while len(out) < n:
        out = (out + " " + words[k % len(words)]).strip()
        k += 1
    return out[:n].rstrip()


@pytest.mark.parametrize("n", [70, 130, 200])
@pytest.mark.parametrize("slot", ["ecole", "classe", "periode", "tous"])
def test_cover_long_texts_never_touch_rules(config, capsys, n, slot) -> None:
    """Classe, école ou période très longues : deux lignes au plus, jamais sur les filets."""
    texts = {"ecole": "École Jules Ferry", "classe": "PS", "periode": "Mai 2026"}
    for key in texts:
        if slot in (key, "tous"):
            texts[key] = _long(n)
    cover = Cover(title="JOURNAL DE CLASSE", photo_paths=[], source_dir=Path("."), **texts)
    layout = build_cover_layout(cover, make_photos([(1600, 1200)] * 6), config)
    blocks = [t for t in layout.texts if t.role == "cover_masthead"]
    assert len(blocks) == 3
    inks = _assert_no_overlap(blocks, config.theme)
    first_rule = min(config.page.cover.rule_ys_mm)
    for block, (_left, _right, top, bottom, size) in zip(
            sorted(blocks, key=lambda b: _ink(b, config.theme)[0]), inks):
        gap = first_rule - bottom  # écart mesuré entre le texte et le premier filet
        assert gap >= 1.0, f"{gap:.2f} mm seulement au-dessus du filet"
        assert top >= 12.0 and size >= 7.0
        lines = textfit.wrap_text(block.text, "Helvetica", size, block.rect_mm.w * textfit.MM)
        assert len(lines) <= 2
    shortened = [b.text for b in blocks if b.text.endswith("…")]
    err = capsys.readouterr().err
    if n == 70 or (n == 130 and slot != "tous"):
        # Textes de 70 caractères, ou un seul texte de 130 : rien n'est coupé.
        assert not shortened and "raccourci" not in err
    if n == 200 and slot == "tous":
        assert shortened
    if shortened:  # signalé, coupé entre deux mots, début conservé
        assert "raccourci" in err
        for text in shortened:
            assert _long(n).startswith(text[:-1]) and len(text) > n // 3


def test_cover_single_long_class_uses_free_width(config) -> None:
    """Une classe longue seule prend la place libre au lieu d'un tiers de la largeur."""
    cover = Cover(title="J", photo_paths=[], source_dir=Path("."),
                  ecole="École Jules Ferry", classe=_long(130), periode="Mai 2026")
    layout = build_cover_layout(cover, make_photos([(1600, 1200)] * 6), config)
    classe = next(t for t in layout.texts if t.role == "cover_masthead" and t.align == "center")
    assert classe.rect_mm.w > (196 - 14) / 3 + 20
