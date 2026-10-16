# journal_automatique

Génération automatique des pages d'un **journal d'école maternelle** prêt à imprimer.

L'objectif est de supprimer la mise en page manuelle tout en conservant un rendu
esthétique et homogène : pour chaque activité (un titre, une courte description et
un dossier de photos), le programme produit **une page A4** au rendu « fait main ».

## Application Windows (le plus simple)

Télécharger **`Journal de classe.exe`** (onglet *Releases* du dépôt, ou onglet
*Actions* ▸ dernière exécution ▸ *Artifacts*), puis double-cliquer dessus : aucune
installation, pas besoin de Python. Une fenêtre permet de créer le journal, de
saisir les textes, d'ajouter les photos et de générer le PDF et le PowerPoint.
Mode d'emploi : [`packaging/LISEZ-MOI.txt`](packaging/LISEZ-MOI.txt).

La même fenêtre se lance depuis les sources avec `python -m journal.gui`.
L'exe est construit automatiquement par GitHub sous Windows
(`.github/workflows/application-windows.yml`) ; à la main :
`pyinstaller packaging/journal.spec --noconfirm`.

## Démarrage rapide sans l'application (Mac, Windows)

1. **Une seule fois** : installer Python 3.11 ou plus récent depuis
   [python.org](https://www.python.org/downloads/) (sous Windows, cocher
   « Add python.exe to PATH »).
2. Ranger les photos et les textes : un dossier par activité (voir
   [En ligne de commande (avancé)](#en-ligne-de-commande-avancé), qui décrit l'organisation des dossiers).
3. **Double-cliquer** sur le lanceur :
   - Mac : `Generer_journal.command` (la toute première fois : clic droit ▸ Ouvrir) ;
   - Windows : `generer_journal.bat`.

   Au premier lancement, il installe tout seul ce qu'il faut (quelques minutes,
   connexion Internet nécessaire). Une fenêtre demande ensuite le dossier du
   journal ; le dernier dossier utilisé est proposé par défaut.
4. Le dossier s'ouvre à la fin avec :
   - `journal.pdf` — prêt à imprimer ;
   - `journal.pptx` — la même chose en PowerPoint, pour retoucher à la main.

### Les photos

- **Toutes les photos du dossier sont utilisées**, aucune n'est oubliée.
- Elles sont rangées dans l'**ordre chronologique** (date de prise de vue
  enregistrée par la tablette). Pour revenir à l'ordre des noms de fichiers :
  `ordre = "nom"` dans `config/page.toml`. Une photo sans date enregistrée
  (capture d'écran, image reçue par messagerie) est placée selon la date de son
  fichier.
- Elles ne sont **jamais déformées**. Pour remplir joliment la page, elles peuvent
  être légèrement recadrées (15 % de la surface au plus) : le programme évite de
  couper les têtes (détection des visages, et à défaut il rogne plutôt le bas de la
  photo) et garde le contenu (le livre, le dessin…) plutôt que le fond.
- Un recadrage ne convient pas ? Dans `journal.pptx`, double-cliquez la photo puis
  utilisez **Rogner** : la photo entière est conservée, on peut déplacer le cadrage.
- Formats acceptés : JPEG, PNG, WebP, HEIC (iPad / iPhone).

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
- Rendu **PDF** (ReportLab) **et PowerPoint éditable** `.pptx` (python-pptx),
  générés ensemble à partir du même `PageLayout`.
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
imaging         → pour chaque photo : ratio, orientation, date EXIF, têtes,
                  profil de contenu ; tri chronologique
layout.justified→ mosaïque justifiée (rangées de hauteur égale, bord à bord) ;
                  le ratio de chaque case = ratio de la photo recadrée (≤ 15 %)
layout.engine   → en-tête + colonne de texte + mosaïque        → PageLayout (JSON)
render.images   → orientation, recadrage, réduction à 300 dpi (commun aux rendus)
render.pdf      → dessine le PageLayout avec ReportLab          → journal.pdf
render.pptx     → même PageLayout, objets déplaçables           → journal.pptx
```

## Contraintes de composition

- Détection automatique de l'orientation (portrait, paysage, carré).
- Les photos **conservent leurs proportions** : chaque case de la mosaïque a
  exactement le ratio de la photo recadrée ; recadrage léger seulement si besoin,
  **≤ 15 % de la surface**, placé pour garder les têtes et le contenu.
- Les photos suivent l'ordre chronologique (lecture gauche → droite, haut → bas).
- Objectifs : usage optimal de l'espace, tailles harmonieuses, alignements réguliers,
  marges homogènes, aspect professionnel.

## Installation (développeurs)

Les lanceurs s'en chargent automatiquement. À la main :

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e .            # tout le nécessaire (PDF, PowerPoint, visages, HEIC)
pip install -e ".[dev]"     # + outils de test : python -m pytest
```

## Utilisation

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

✅ Version fonctionnelle de bout en bout (`loader → imaging → layout → render`).

Pistes pour la suite :
- version Mac de l'application (même code, construction sur macOS) ;
- variantes de composition (photo « vedette », légendes).
