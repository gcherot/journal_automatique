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
- Mise en page = **mosaïque « justifiée »** : des rangées de photos de même hauteur,
  aux largeurs proportionnelles à leurs ratios, alignées bord à bord — comme une
  composition faite main. Pas de gabarit par nombre de photos : **fonctionne pour un
  nombre quelconque** de photos.
- Représentation intermédiaire **`PageLayout`** (JSON) : contrat entre le moteur de
  layout et le rendu, ce qui permet de brancher plusieurs exports.
- Rendu PDF via **ReportLab** ; export **PPTX** éditable prévu via `python-pptx`.
- Thème propre au journal (identité indépendante).

## Structure d'une page

Reproduit la maquette du journal :

- **En-tête** : encadré beige (domaine + compétences) à gauche, classe et période à
  droite ;
- **colonne de texte** à gauche : accroche en gras puis description ;
- **zone photos en « L »** : à droite de la colonne de texte, puis en pleine largeur
  en dessous. La mosaïque y est calculée automatiquement.

## Pipeline

```
loader          → Activity { domaine, compétences, classe, période,
                             accroche, description, [chemins photos] }
imaging         → pour chaque photo : ratio, orientation, EXIF, zone importante
layout.justified→ mosaïque justifiée (rangées de hauteur égale, bord à bord),
                  étirement borné par le budget de recadrage (≤ 15 %)
layout.engine   → en-tête + colonne de texte + mosaïque        → PageLayout (JSON)
render.pdf      → dessine le PageLayout avec ReportLab          → journal.pdf
```

## Contraintes de composition

- Détection automatique de l'orientation (portrait, paysage, carré).
- Les photos **conservent leurs proportions** ; recadrage léger seulement si besoin,
  **≤ 15 % de la surface**, centré pour éviter les éléments importants (visages).
- L'ordre des photos peut être modifié pour améliorer la composition.
- Objectifs : usage optimal de l'espace, tailles harmonieuses, alignements réguliers,
  marges homogènes, aspect professionnel.

### Tailles uniformes (par défaut)

Pour des photos d'enfants, **aucun ne doit être mis en avant** : par défaut, les
photos **de même format ont la même taille** (à **15 %** près), sans recadrage. La
page peut alors ne pas se remplir complètement (un peu de blanc en bas) — c'est le
prix de l'équité.

Pour revenir à la mosaïque à **tailles libres** (remplissage maximal) :

```bash
journal mon_journal/ --tailles-variables --out journal.pdf
```

Le double-clic le demande aussi (« Photos de même taille ? »). Le défaut se règle
dans `config/page.toml`, section `[layout]` (`uniform_sizes`, `uniform_tolerance`).

## Installation

```bash
pip install -e .            # base (Pillow + ReportLab)
pip install -e ".[faces]"   # + détection de visages (OpenCV, optionnel)
pip install -e ".[dev]"     # + outils de test
```

## Utilisation

### Le plus simple : double-clic

Après l'installation (voir plus bas), double-cliquez sur le lanceur correspondant à
votre système :

- **macOS** : `Generer_journal.command` (la première fois : clic droit ▸ Ouvrir) ;
- **Windows** : `generer_journal.bat`.

Il **demande le dossier du journal** (par défaut `examples`, tapez un autre chemin
pour vos propres dossiers) et crée le PDF **dans ce même dossier**, sous le nom
`journal.pdf` (ex. `examples/journal.pdf`).

Équivalent en ligne de commande :

```bash
python generer_journal.py
```

### En ligne de commande (avancé)

Une activité = une page :

```bash
journal examples/activite_demo --out journal.pdf
```

Un **journal complet** = un dossier parent contenant une activité par sous-dossier.
Chaque sous-dossier devient une page, dans l'ordre alphabétique (préfixez par
`01_`, `02_`… pour imposer l'ordre) ; toutes les pages sont fusionnées dans un seul
PDF, **numérotées en bas au centre** :

```
mon_journal/
├── 01_ludotheque/   (activite.toml + photos/)
├── 02_jardinage/    (activite.toml + photos/)
└── 03_peinture/     (activite.toml + photos/)
```

```bash
journal mon_journal/ --out journal.pdf
```

On peut aussi lister explicitement les dossiers dans l'ordre voulu :

```bash
journal 02_jardinage/ 01_ludotheque/ --out journal.pdf
```

### Page de couverture

Ajoutez un dossier de **couverture** (un `couverture.toml` + un `photos/`) : il
devient la **première page** du journal, **non numérotée** (la première activité
est alors la page 1). Il est détecté automatiquement s'il se trouve parmi les
dossiers, ou indiqué via `--cover` :

```
mon_journal/
├── 00_couverture/   (couverture.toml + photos/)   ← page de couverture
├── 01_ludotheque/   (activite.toml + photos/)
└── 02_jardinage/    (activite.toml + photos/)
```

```bash
journal mon_journal/ --out journal.pdf
# ou explicitement :
journal mon_journal/ --cover mon_journal/00_couverture --out journal.pdf
```

La couverture reprend la maquette : masthead (école / classe / période), grand
titre (police **Raleway**) + **numéro d'édition** (champ `numero`, à côté du titre),
sous-titre, **bandeau de texte à gauche** (champ `sommaire`) et **mosaïque de photos
à droite** (5 à 15 photos). Voir `examples/couverture_demo/`.

Deux images optionnelles, à déposer dans le dossier de couverture :
- `logo = "logo.png"` — le **logo de l'école**, placé en haut à gauche ;
- `photo_ronde = "celeste.jpg"` — un **avatar rond** dans le bandeau (tête d'un
  nouvel élève), rogné en cercle et centré sur le visage.

Tous les champs de l'en-tête d'activité (`domaine`, `competences`, `classe`,
`periode`) et de la couverture (sauf `titre`) sont optionnels ; un champ vide est
simplement omis. La numérotation des pages se règle dans `config/page.toml`
(section `[footer]`).

**Héritage couverture → activités** : si une activité ne précise pas `classe` ou
`periode`, elle **reprend automatiquement** celles de la couverture. Inutile donc de
les répéter dans chaque `activite.toml` ; renseignez-les une fois dans
`couverture.toml`. Une valeur écrite dans une activité reste prioritaire.

## État

✅ **Version fonctionnelle de bout en bout** : `loader → imaging → layout →
render.pdf` produit une page A4 imprimable au style de la maquette (en-tête, texte à
gauche, mosaïque justifiée). Photos sans déformation, recadrage borné à 15 % centré
sur les visages détectés (OpenCV, optionnel).

Pistes de raffinement :
- carte de saillance générale en complément des visages ;
- variantes de composition (photo « vedette » mise en avant, légendes) ;
- export **PPTX** éditable (contrat `PageLayout` déjà commun au PDF).

OpenCV et python-pptx sont **optionnels** : en leur absence, la saillance retombe
sur un centrage géométrique et l'export PPTX est simplement indisponible.
