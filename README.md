# journal_automatique

Génération automatique des pages d'un **journal d'école maternelle** prêt à imprimer.

L'objectif est de supprimer la mise en page manuelle tout en conservant un rendu
esthétique et homogène : pour chaque activité (un titre, une courte description et
un dossier de photos), le programme produit **une page A4** au rendu « fait main ».

## Principe

- **Entrée** : un dossier par activité contenant `activite.toml` (titre + description)
  et un sous-dossier `photos/`.
- **1 activité = 1 page A4.**
- La structure de page est fixe (emplacements du titre, de la description et de la
  zone photos) ; **à l'intérieur de la zone photos, la disposition est calculée
  automatiquement** selon le nombre de photos et leurs proportions.

## Choix techniques

- Python ≥ 3.11.
- Mise en page = **gabarits** (grilles décrites en JSON) **+ ajustement
  algorithmique** (solver) aux proportions réelles des photos.
- Représentation intermédiaire **`PageLayout`** (JSON) : contrat entre le moteur de
  layout et le rendu, ce qui permet de brancher plusieurs exports.
- Rendu PDF via **ReportLab** ; export **PPTX** éditable prévu via `python-pptx`.
- Thème propre au journal (identité indépendante).

## Pipeline

```
loader          → Activity { titre, description, [chemins photos] }
imaging         → pour chaque photo : ratio, orientation, EXIF, zone importante
layout.selector → choisit des gabarits candidats (selon N photos + orientations)
layout.solver   → affecte les photos aux cellules (l'ordre peut changer),
                  ajuste les tailles aux ratios réels, calcule rects + recadrages ≤ 15 %
layout.scoring  → note chaque candidat (espace, crop, alignement, marges)
layout.engine   → garde le meilleur                          → PageLayout (JSON)
render.pdf      → dessine le PageLayout avec ReportLab        → journal.pdf
```

## Contraintes de composition

- Détection automatique de l'orientation (portrait, paysage, carré).
- Recadrage léger autorisé : **≤ 15 % de la surface** originale, en évitant les
  éléments importants.
- L'ordre des photos peut être modifié pour améliorer la composition.
- Objectifs : usage optimal de l'espace, tailles harmonieuses, alignements réguliers,
  marges homogènes, aspect professionnel.

## Installation

```bash
pip install -e ".[dev]"
```

## Utilisation

```bash
journal examples/activite_demo --out journal.pdf
```

## État

🚧 Squelette en cours. Les modules `imaging → layout → render` exposent leurs
signatures et docstrings ; la logique est implémentée progressivement.
