"""Application graphique « Journal de classe » (Windows, Mac, Linux).

Une fenêtre pour préparer le journal **sans manipuler de dossiers** :

- à gauche, la liste des pages (couverture puis activités), que l'on ajoute,
  supprime et réordonne avec des boutons ;
- à droite, le formulaire de la page choisie (textes) et ses photos en vignettes,
  avec « Ajouter des photos… » et « Retirer » ;
- en bas, le bouton **Générer le journal**, qui crée le PDF et le PowerPoint dans
  le dossier du journal, puis propose de les ouvrir.

Toute la logique (fichiers, ordre des pages, copie des photos) est dans
:mod:`journal.projet` ; ce module ne fait que l'affichage. Les textes sont
enregistrés automatiquement (changement de page, génération, fermeture).

Lancement : ``python -m journal.gui`` ou l'application ``Journal de classe.exe``.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from PIL import Image, ImageOps, ImageTk

from journal.fichiers import FichierOccupe
from journal.projet import (
    Journal,
    Page,
    PageIntrouvable,
    PagesMisesDeCote,
    RenommageInterrompu,
)

#: Fichier mémorisant le dernier journal ouvert (dans le dossier personnel).
_SETTINGS = Path.home() / ".journal_de_classe.json"
#: Côté (px) des vignettes de photos.
_THUMB = 120
#: Types de fichiers proposés dans la fenêtre « Ajouter des photos ».
_IMAGE_TYPES = [
    ("Photos", "*.jpg *.jpeg *.jfif *.png *.heic *.heif *.webp *.tif *.tiff *.bmp *.gif "
               "*.JPG *.JPEG *.PNG *.HEIC"),
    ("Tous les fichiers", "*.*"),
]
_TITLE = "Journal de classe"


# --------------------------------------------------------------------------- #
# Petits utilitaires
# --------------------------------------------------------------------------- #
def open_with_system(path: Path) -> None:
    """Ouvre un fichier ou un dossier avec l'application par défaut du système."""
    try:
        if sys.platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.run(["open", str(path)], check=False)
        else:
            subprocess.run(["xdg-open", str(path)], check=False)
    except OSError as exc:
        messagebox.showerror(_TITLE, f"Impossible d'ouvrir :\n{path}\n\n{exc}")


def _load_settings() -> dict:
    try:
        return json.loads(_SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_settings(data: dict) -> None:
    with contextlib.suppress(OSError):
        _SETTINGS.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def message_long(parent: tk.Misc, text: str, warning: bool = True) -> None:
    """Affiche un message qui peut être long, sans jamais dépasser de l'écran.

    Fenêtre à la hauteur limitée (texte défilant si besoin) dont le bouton OK reste
    toujours visible, même sur un portable de 768 px de haut. Un message court passe
    par la fenêtre habituelle du système.
    """
    if len(text) <= 500 and text.count("\n") < 10:
        show = messagebox.showwarning if warning else messagebox.showinfo
        show(_TITLE, text, parent=parent)
        return
    win = tk.Toplevel(parent)
    win.title(_TITLE)
    win.transient(parent)
    win.resizable(True, True)
    # Bouton d'abord, en bas : il garde sa place quelle que soit la longueur du texte.
    bottom = ttk.Frame(win, padding=(12, 6, 12, 12))
    bottom.pack(side="bottom", fill="x")
    ok = ttk.Button(bottom, text="OK", command=win.destroy)
    ok.pack(side="right")
    body = ttk.Frame(win, padding=(12, 12, 12, 0))
    body.pack(side="top", fill="both", expand=True)
    icon = "::tk::icons::warning" if warning else "::tk::icons::information"
    with contextlib.suppress(tk.TclError):
        ttk.Label(body, image=icon).pack(side="left", anchor="n", padx=(0, 10))
    scroll = ttk.Scrollbar(body, orient="vertical")
    box = tk.Text(body, wrap="word", width=70, relief="flat", borderwidth=0,
                  background=win.cget("background"), font="TkDefaultFont",
                  yscrollcommand=scroll.set)
    scroll.configure(command=box.yview)
    box.insert("1.0", text)
    box.configure(state="disabled")
    # Hauteur : le texte entier s'il est court, sinon au plus la moitié de l'écran.
    box.pack(side="left", fill="both", expand=True)
    win.update_idletasks()
    counted = box.count("1.0", "end", "displaylines")
    lines = counted[0] if isinstance(counted, tuple) else (counted or text.count("\n") + 1)
    line_px = max(14, tkfont.nametofont("TkDefaultFont").metrics("linespace"))
    max_lines = max(8, (win.winfo_screenheight() // 2) // line_px)
    box.configure(height=min(max_lines, max(lines, 6)))
    scroll.pack(side="right", fill="y", before=box)
    win.bind("<Return>", lambda _e: win.destroy())
    win.bind("<Escape>", lambda _e: win.destroy())
    win.update_idletasks()
    # Centrée sur la fenêtre principale, sans sortir de l'écran.
    x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_reqheight()) // 3
    x = max(0, min(x, win.winfo_screenwidth() - win.winfo_reqwidth()))
    y = max(0, min(y, win.winfo_screenheight() - win.winfo_reqheight() - 40))
    win.geometry(f"+{x}+{y}")
    ok.focus_set()
    with contextlib.suppress(tk.TclError):
        win.grab_set()
    parent.wait_window(win)


def _make_thumbnail(path: Path) -> Image.Image:
    """Vignette carrée d'une photo (orientation EXIF appliquée, lecture rapide)."""
    with Image.open(path) as img:
        img.draft("RGB", (_THUMB * 2, _THUMB * 2))
        img = ImageOps.exif_transpose(img).convert("RGB")
        return ImageOps.fit(img, (_THUMB, _THUMB))


# --------------------------------------------------------------------------- #
# Vignettes des photos d'une page
# --------------------------------------------------------------------------- #
class PhotoGrid(ttk.Frame):
    """Grille défilante de vignettes ; un clic sélectionne / désélectionne."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0, height=2 * (_THUMB + 34))
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.inner = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda _e: self._layout())
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.canvas.bind_all("<MouseWheel>", self._on_wheel, add="+")

        self.photos: list[Path] = []
        self.selected: set[Path] = set()
        self._cells: dict[Path, tk.Label] = {}
        self._images: dict[Path, ImageTk.PhotoImage] = {}  # garde les images en vie
        self._cache: dict[tuple[str, float], Image.Image] = {}
        self._pending: list[Path] = []
        # Image vide de la taille d'une vignette : la grille a sa taille finale
        # avant même le chargement des photos.
        self._blank = ImageTk.PhotoImage(Image.new("RGB", (_THUMB, _THUMB), "#eeeeee"))
        self.empty = ttk.Label(self.inner, foreground="#777",
                               text="Aucune photo. Cliquez sur « Ajouter des photos… ».")

    def _on_wheel(self, event: tk.Event) -> None:
        if str(event.widget).startswith(str(self.canvas)):
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def show(self, photos: list[Path]) -> None:
        """Affiche les vignettes de ``photos`` (chargées progressivement)."""
        for cell in self._cells.values():
            cell.destroy()
        self._cells.clear()
        self._images.clear()
        self.photos = list(photos)
        self.selected &= set(photos)
        self.empty.grid_forget()
        if not photos:
            self.empty.grid(row=0, column=0, padx=8, pady=8)
        for path in photos:
            cell = tk.Label(self.inner, text=path.name[:18], compound="top",
                            image=self._blank, bd=3, relief="flat",
                            font=("TkDefaultFont", 8), bg="#ffffff")
            cell.bind("<Button-1>", lambda _e, p=path: self._toggle(p))
            self._cells[path] = cell
            self._paint(path)
        self._layout()
        self._pending = list(photos)
        self.after(10, self._load_next)

    def _load_next(self) -> None:
        """Charge une vignette à la fois, pour que la fenêtre reste réactive."""
        if not self._pending:
            return
        path = self._pending.pop(0)
        cell = self._cells.get(path)
        if cell is not None:
            try:
                key = (str(path), path.stat().st_mtime)
                if key not in self._cache:
                    self._cache[key] = _make_thumbnail(path)
                self._images[path] = ImageTk.PhotoImage(self._cache[key])
                cell.configure(image=self._images[path])
            except Exception:  # photo illisible : on garde le nom, en rouge
                cell.configure(text=f"⚠ illisible\n{path.name[:18]}", fg="#b00020")
        self.after(1, self._load_next)

    def _layout(self) -> None:
        width = max(self.canvas.winfo_width(), _THUMB + 20)
        cols = max(1, width // (_THUMB + 20))
        for i, path in enumerate(self.photos):
            self._cells[path].grid(row=i // cols, column=i % cols, padx=4, pady=4)

    def _toggle(self, path: Path) -> None:
        self.selected ^= {path}
        self._paint(path)

    def _paint(self, path: Path) -> None:
        chosen = path in self.selected
        self._cells[path].configure(relief="solid" if chosen else "flat",
                                    bg="#cfe3ff" if chosen else "#ffffff")


# --------------------------------------------------------------------------- #
# Formulaire d'une page
# --------------------------------------------------------------------------- #
class PageEditor(ttk.Frame):
    """Textes et photos de la page sélectionnée."""

    def __init__(self, master: tk.Misc, app: App) -> None:
        super().__init__(master, padding=(12, 8))
        self.app = app
        self.page: Page | None = None
        self._widgets: dict[str, tk.Widget] = {}

        self.heading = ttk.Label(self, style="Heading.TLabel")
        self.heading.pack(anchor="w")
        self.form = ttk.Frame(self)
        self.form.pack(fill="x", pady=(6, 10))
        self.form.columnconfigure(1, weight=1)

        bar = ttk.Frame(self)
        bar.pack(fill="x")
        self.photos_label = ttk.Label(bar, style="Section.TLabel")
        self.photos_label.pack(side="left")
        ttk.Button(bar, text="Retirer la sélection", command=self.remove_photos).pack(
            side="right")
        ttk.Button(bar, text="Ajouter des photos…", style="Accent.TButton",
                   command=self.add_photos).pack(side="right", padx=6)
        ttk.Label(self, foreground="#666", text=(
            "Les photos sont copiées dans le journal (les originaux ne bougent pas) et "
            "rangées par date de prise de vue. Cliquez une vignette pour la sélectionner."
        ), wraplength=560).pack(anchor="w", pady=(2, 4))
        self.grid_photos = PhotoGrid(self)
        self.grid_photos.pack(fill="both", expand=True)

        self.special = ttk.Frame(self)  # logo / photo ronde (couverture seulement)

    # -- Affichage ----------------------------------------------------------- #
    def show(self, page: Page | None) -> None:
        self.page = page
        for child in self.form.winfo_children():
            child.destroy()
        self._widgets.clear()
        self.special.pack_forget()
        if page is None:
            self.heading.configure(text="")
            self.grid_photos.show([])
            return

        self.heading.configure(text="Couverture" if page.is_cover else "Activité")
        for row, f in enumerate(page.fields):
            ttk.Label(self.form, text=f.label).grid(row=row, column=0, sticky="nw",
                                                   padx=(0, 10), pady=3)
            if f.multiline:
                widget = tk.Text(self.form, height=5 if f.key in ("description", "sommaire")
                                 else 3, wrap="word", font=("TkDefaultFont", 10),
                                 relief="solid", bd=1, undo=True)
                widget.insert("1.0", page.values.get(f.key, ""))
            else:
                widget = ttk.Entry(self.form)
                widget.insert(0, page.values.get(f.key, ""))
            widget.grid(row=row, column=1, sticky="ew", pady=3)
            if f.help:
                ttk.Label(self.form, text=f.help, foreground="#777").grid(
                    row=row, column=2, sticky="nw", padx=(8, 0), pady=3)
            self._widgets[f.key] = widget

        if page.is_cover:
            self._build_special(page)
        self.refresh_photos()

    def _build_special(self, page: Page) -> None:
        for child in self.special.winfo_children():
            child.destroy()
        for row, (key, label) in enumerate((("logo", "Logo de l'école"),
                                            ("photo_ronde", "Photo ronde (bandeau)"))):
            current = page.special_image(key)
            ttk.Label(self.special, text=label).grid(row=row, column=0, sticky="w",
                                                     padx=(0, 10), pady=2)
            ttk.Label(self.special, text=current.name if current else "(aucune)",
                      foreground="#555").grid(row=row, column=1, sticky="w")
            ttk.Button(self.special, text="Choisir…",
                       command=lambda k=key: self.choose_special(k)).grid(
                row=row, column=2, padx=6, pady=2)
            if current:
                ttk.Button(self.special, text="Retirer",
                           command=lambda k=key: self.clear_special(k)).grid(row=row, column=3)
        self.special.pack(fill="x", before=self.photos_label.master, pady=(0, 10))

    def refresh_photos(self) -> None:
        photos = self.page.photos(chronological=True) if self.page else []
        what = "de la mosaïque" if self.page and self.page.is_cover else "de la page"
        self.photos_label.configure(text=f"Photos {what} : {len(photos)}")
        self.grid_photos.show(photos)

    # -- Enregistrement ------------------------------------------------------ #
    def collect(self) -> bool:
        """Recopie les champs dans la page ; renvoie vrai si quelque chose a changé."""
        if self.page is None:
            return False
        changed = False
        for key, widget in self._widgets.items():
            if isinstance(widget, tk.Text):
                value = widget.get("1.0", "end-1c").strip()
            else:
                value = widget.get().strip()
            if self.page.values.get(key, "") != value:
                self.page.values[key] = value
                changed = True
        return changed

    # -- Actions photos ------------------------------------------------------ #
    def add_photos(self) -> None:
        if self.page is None:
            return
        files = filedialog.askopenfilenames(
            parent=self, title="Choisissez les photos à ajouter", filetypes=_IMAGE_TYPES,
            initialdir=self.app.settings.get("photos_dir") or str(Path.home()))
        if not files:
            return
        self.app.settings["photos_dir"] = str(Path(files[0]).parent)
        _save_settings(self.app.settings)
        added = self.page.add_photos([Path(f) for f in files])
        skipped = len(files) - len(added)
        self.refresh_photos()
        message = f"{len(added)} photo(s) ajoutée(s)."
        if skipped:
            message += f" {skipped} non ajoutée(s) : déjà dans la page, ou format non reconnu."
        self.app.set_status(message)

    def remove_photos(self) -> None:
        if self.page is None:
            return
        chosen = [p for p in self.grid_photos.photos if p in self.grid_photos.selected]
        if not chosen:
            messagebox.showinfo(_TITLE, "Cliquez d'abord sur les vignettes à retirer.")
            return
        if not messagebox.askyesno(_TITLE, f"Retirer {len(chosen)} photo(s) de cette page ?\n"
                                   "(Elles restent récupérables dans la corbeille du journal.)"):
            return
        removed = 0
        for photo in chosen:
            try:
                self.page.remove_photo(photo, self.app.journal.trash)
                removed += 1
            except OSError as exc:  # photo ouverte ailleurs : on le dit, sans doublon
                self.app.show_busy(exc)
                break
        self.refresh_photos()
        self.app.set_status(f"{removed} photo(s) retirée(s).")

    def choose_special(self, key: str) -> None:
        file = filedialog.askopenfilename(parent=self, title="Choisissez l'image",
                                          filetypes=_IMAGE_TYPES)
        if file and self.page is not None:
            self.page.set_special_image(key, Path(file))
            self.page.save()
            self._build_special(self.page)

    def clear_special(self, key: str) -> None:
        if self.page is not None:
            self.page.set_special_image(key, None)
            self.page.save()
            self._build_special(self.page)


# --------------------------------------------------------------------------- #
# Fenêtre principale
# --------------------------------------------------------------------------- #
class App(tk.Tk):
    """Fenêtre principale : accueil, puis édition du journal et génération."""

    def __init__(self, journal_dir: Path | None = None) -> None:
        super().__init__()
        self.title(_TITLE)
        self.geometry("1080x760")
        self.minsize(900, 600)
        self.settings = _load_settings()
        self.journal: Journal | None = None
        self._events: queue.Queue = queue.Queue()
        self._busy = False
        self._setup_style()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.welcome = self._build_welcome()
        self.main = self._build_main()

        last = journal_dir or (Path(self.settings["journal"])
                               if self.settings.get("journal") else None)
        if last and Journal.is_journal(last):
            self.open_journal(last)
        else:
            self.welcome.pack(fill="both", expand=True)

    # -- Construction -------------------------------------------------------- #
    def _setup_style(self) -> None:
        style = ttk.Style(self)
        if "vista" not in style.theme_names() and "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Heading.TLabel", font=("TkDefaultFont", 14, "bold"))
        style.configure("Section.TLabel", font=("TkDefaultFont", 11, "bold"))
        style.configure("Big.TButton", font=("TkDefaultFont", 12, "bold"), padding=(18, 10))
        style.configure("Accent.TButton", font=("TkDefaultFont", 10, "bold"))

    def _build_welcome(self) -> ttk.Frame:
        frame = ttk.Frame(self, padding=40)
        ttk.Label(frame, text=_TITLE, font=("TkDefaultFont", 22, "bold")).pack(pady=(60, 8))
        ttk.Label(frame, text="Préparez les pages, ajoutez les photos, puis générez le "
                  "journal à imprimer.", foreground="#555").pack(pady=(0, 30))
        ttk.Button(frame, text="Créer un nouveau journal", style="Big.TButton",
                   command=self.new_journal).pack(pady=6, ipadx=20)
        ttk.Button(frame, text="Ouvrir un journal existant", style="Big.TButton",
                   command=self.choose_journal).pack(pady=6, ipadx=12)
        return frame

    def _build_main(self) -> ttk.Frame:
        frame = ttk.Frame(self)

        # Barre du haut : journal ouvert.
        top = ttk.Frame(frame, padding=(12, 8))
        top.pack(fill="x")
        self.journal_label = ttk.Label(top, style="Section.TLabel")
        self.journal_label.pack(side="left")
        ttk.Button(top, text="Nouveau journal…", command=self.new_journal).pack(side="right")
        ttk.Button(top, text="Ouvrir un autre journal…",
                   command=self.choose_journal).pack(side="right", padx=6)
        ttk.Separator(frame).pack(fill="x")

        # Bas : génération.
        bottom = ttk.Frame(frame, padding=(12, 10))
        bottom.pack(side="bottom", fill="x")
        self.generate_btn = ttk.Button(bottom, text="Générer le journal", style="Big.TButton",
                                       command=self.generate)
        self.generate_btn.pack(side="left")
        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=160)
        self.status = ttk.Label(bottom, text="", wraplength=420)
        self.status.pack(side="left", padx=12)
        self.open_buttons = ttk.Frame(bottom)
        self.open_buttons.pack(side="right")
        for text, getter in (("Ouvrir le PDF", lambda: self.journal.pdf_path),
                             ("Ouvrir le PowerPoint", lambda: self.journal.pptx_path),
                             ("Ouvrir le dossier", lambda: self.journal.root)):
            ttk.Button(self.open_buttons, text=text,
                       command=lambda g=getter: self._open(g())).pack(side="left", padx=3)
        ttk.Separator(frame).pack(side="bottom", fill="x")

        # Centre : liste des pages | formulaire.
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body, padding=(12, 8), width=290)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)  # largeur fixe : les boutons restent lisibles
        ttk.Label(left, text="Pages du journal", style="Section.TLabel").pack(anchor="w")
        self.page_list = tk.Listbox(left, activestyle="none", exportselection=False,
                                    font=("TkDefaultFont", 11), relief="solid", bd=1,
                                    selectbackground="#2f6fdb", width=30)
        self.page_list.pack(fill="both", expand=True, pady=6)
        self.page_list.bind("<<ListboxSelect>>", lambda _e: self._on_select())
        buttons = ttk.Frame(left)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="+ Activité", command=self.add_activity).grid(
            row=0, column=0, sticky="ew", padx=2, pady=2)
        self.cover_btn = ttk.Button(buttons, text="+ Couverture", command=self.add_cover)
        self.cover_btn.grid(row=0, column=1, sticky="ew", padx=2, pady=2)
        ttk.Button(buttons, text="▲ Monter", command=lambda: self.move(-1)).grid(
            row=1, column=0, sticky="ew", padx=2, pady=2)
        ttk.Button(buttons, text="▼ Descendre", command=lambda: self.move(1)).grid(
            row=1, column=1, sticky="ew", padx=2, pady=2)
        ttk.Button(buttons, text="Supprimer la page", command=self.remove_page).grid(
            row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=2)
        buttons.columnconfigure((0, 1), weight=1, uniform="b")
        ttk.Separator(body, orient="vertical").pack(side="left", fill="y")

        self.editor = PageEditor(body, self)
        self.editor.pack(side="left", fill="both", expand=True)
        return frame

    # -- Journal ------------------------------------------------------------- #
    def new_journal(self) -> None:
        if not self._save_current():
            return
        folder = filedialog.askdirectory(
            parent=self, mustexist=False,
            title="Choisissez (ou créez) un dossier VIDE pour le nouveau journal")
        if not folder:
            return
        folder = Path(folder)
        if Journal.is_journal(folder):
            if messagebox.askyesno(_TITLE, "Ce dossier contient déjà un journal.\n"
                                   "Voulez-vous l'ouvrir ?"):
                self.open_journal(folder)
            return
        self.open_journal(Journal.create(folder).root)

    def choose_journal(self) -> None:
        if not self._save_current():
            return
        folder = filedialog.askdirectory(parent=self, title="Choisissez le dossier du journal")
        if not folder:
            return
        if not Journal.is_journal(Path(folder)):
            if messagebox.askyesno(_TITLE, "Ce dossier ne contient pas encore de journal.\n"
                                   "Voulez-vous en créer un ici ?"):
                self.open_journal(Journal.create(Path(folder)).root)
            return
        self.open_journal(Path(folder))

    def open_journal(self, folder: Path) -> None:
        try:
            self.journal = Journal(folder)
        except (OSError, ValueError) as exc:
            messagebox.showerror(_TITLE, f"Impossible d'ouvrir ce journal :\n\n{exc}")
            return
        # Dossiers de la version 1.0, renommés ou créés à la main : remis en ordre.
        rangement = self.journal.ranger_dossiers()
        self.settings["journal"] = str(self.journal.root)
        _save_settings(self.settings)
        self.welcome.pack_forget()
        self.main.pack(fill="both", expand=True)
        self.journal_label.configure(text=f"Journal : {self.journal.root.name}")
        self.title(f"{_TITLE} — {self.journal.root.name}")
        self._update_open_buttons()
        self.set_status("")
        self._refresh_list(select=0)
        message = rangement.message()
        if message:
            # Après l'affichage de la fenêtre, pour que le message apparaisse devant.
            warning = rangement.avertir
            self.after(200, lambda: message_long(self, message, warning))

    # -- Pages --------------------------------------------------------------- #
    def _refresh_list(self, select: int | None = None) -> None:
        self.page_list.delete(0, "end")
        number = 0
        for page in self.journal.pages:
            if page.is_cover:
                self.page_list.insert("end", "  Couverture")
            else:
                number += 1
                self.page_list.insert("end", f"  {number}. {page.label}")
        self.cover_btn.state(["disabled"] if self.journal.cover else ["!disabled"])
        if select is not None and self.journal.pages:
            select = max(0, min(select, len(self.journal.pages) - 1))
            self.page_list.selection_set(select)
            self.page_list.see(select)
            self.editor.show(self.journal.pages[select])
        elif not self.journal.pages:
            self.editor.show(None)

    def _selected_index(self) -> int | None:
        sel = self.page_list.curselection()
        return sel[0] if sel else None

    def _on_select(self) -> None:
        index = self._selected_index()
        if index is None or self.journal.pages[index] is self.editor.page:
            return
        current = self.editor.page
        if not self._save_current():
            return  # dossier disparu : la liste vient d'être relue
        # Le libellé de la page quittée a pu changer (accroche modifiée).
        if current is not None and current in self.journal.pages:
            self._refresh_list()
            self.page_list.selection_set(index)
        self.editor.show(self.journal.pages[index])

    def _save_current(self) -> bool:
        """Enregistre la page affichée ; renvoie faux en cas d'erreur d'écriture."""
        if self.journal is None or self.editor.page is None:
            return True
        try:
            if self.editor.collect():
                self.editor.page.save()
        except PageIntrouvable as exc:  # dossier disparu : on relit le disque
            messagebox.showwarning(_TITLE, str(exc), parent=self)
            self._recharger()
            self._refresh_list(select=0)
            return False
        except OSError as exc:
            messagebox.showerror(_TITLE, f"Impossible d'enregistrer la page :\n\n{exc}")
            return False
        return True

    def _pret(self) -> bool:
        """Vrai si l'on peut réorganiser le journal (aucune page mise de côté).

        Sinon, tente aussitôt de remettre les pages en place (le message dit le
        résultat) et renvoie faux : l'action demandée n'est pas faite, la liste
        affichée ayant pu changer.
        """
        if not self.journal.provisoires():
            return True
        self._recharger()
        self._refresh_list(select=0)
        if not self.journal.provisoires():
            self.set_status("Les pages ont été remises en place : vous pouvez continuer.")
        return False

    def add_activity(self) -> None:
        if not self._save_current():
            return  # dossier disparu : la liste vient d'être relue
        if not self._pret():
            return
        page = self.journal.add_activity("")
        self._refresh_list(select=self.journal.pages.index(page))
        self.set_status("Nouvelle activité ajoutée : saisissez l'accroche et ajoutez les photos.")

    def add_cover(self) -> None:
        if not self._save_current():
            return
        self.journal.add_cover()
        self._refresh_list(select=0)

    def move(self, delta: int) -> None:
        index = self._selected_index()
        if index is None:
            return
        page = self.journal.pages[index]
        if page.is_cover:
            self.set_status("La couverture reste toujours en première page.")
            return
        if not self._save_current():
            return  # dossier disparu : la liste vient d'être relue
        if not self._pret():
            return
        try:
            self.journal.move(page, delta)
        except OSError as exc:
            self.show_busy(exc)
            self._recharger()
            page = next((p for p in self.journal.pages if p.folder == page.folder), page)
        else:
            self._signaler_mis_a_part()
        self._refresh_list(select=self.journal.pages.index(page)
                           if page in self.journal.pages else 0)

    def remove_page(self) -> None:
        index = self._selected_index()
        if index is None:
            return
        page = self.journal.pages[index]
        if not self._pret():
            return
        if not messagebox.askyesno(_TITLE, f"Supprimer la page « {page.label} » ?\n\n"
                                   "Elle est placée dans la corbeille du journal "
                                   "(dossier caché « .corbeille »), donc récupérable."):
            return
        self.editor.page = None  # ne pas réenregistrer une page supprimée
        try:
            self.journal.remove_page(page)
        except OSError as exc:
            self.show_busy(exc)
            self._recharger()
        else:
            self._signaler_mis_a_part()
        self._refresh_list(select=max(0, index - 1))

    def _recharger(self) -> None:
        """Relit le journal après un échec, sans jamais perdre de page de vue.

        Si un renommage n'a pas pu être annulé, des pages sont restées dans un dossier
        provisoire caché : on les récupère aussitôt (sinon elles disparaîtraient de la
        liste et manqueraient au journal généré). Tant que ce n'est pas possible,
        rien n'est renuméroté et les pages cachées n'apparaissent pas.
        """
        self.editor.page = None  # l'ancienne page affichée ne doit pas être réenregistrée
        if self.journal.provisoires():
            message = self.journal.ranger_dossiers().message()
            if message:
                message_long(self, message)
        else:
            self.journal.reload()

    def _signaler_mis_a_part(self) -> None:
        """Prévient si un dossier étranger a été renommé pour libérer le nom d'une page."""
        if self.journal.mis_a_part:
            lignes = [f"• « {old} » s'appelle maintenant « {new} »"
                      for old, new in self.journal.mis_a_part[:4]]
            if len(self.journal.mis_a_part) > 4:
                lignes.append(f"• … et {len(self.journal.mis_a_part) - 4} autre(s)")
            messagebox.showinfo(_TITLE, "Un dossier qui n'est pas une page du journal "
                                "portait le nom d'une page : il a été renommé. Rien n'a "
                                "été effacé.\n\n" + "\n".join(lignes), parent=self)

    def show_busy(self, exc: Exception) -> None:
        """Explique qu'un fichier ouvert ailleurs empêche l'opération (rien n'a changé)."""
        if isinstance(exc, (FichierOccupe, RenommageInterrompu, PagesMisesDeCote,
                            FileNotFoundError)):
            messagebox.showwarning(_TITLE, str(exc))
        else:
            messagebox.showerror(_TITLE, "Impossible de modifier les dossiers du journal.\n"
                                 "Une photo ou un dossier est peut-être ouvert dans un autre "
                                 f"programme : fermez-le, puis réessayez.\n\n{exc}")

    # -- Génération ---------------------------------------------------------- #
    def generate(self) -> None:
        if self._busy or self.journal is None:
            return
        if not self._save_current():
            return
        if not self._pret():  # incident précédent : on récupère d'abord
            return
        problems = self.journal.problems()
        if problems:
            lines = [f"• {page.label if page else 'Journal'} : {msg}"
                     for page, msg in problems[:8]]
            if len(problems) > 8:
                lines.append(f"• … et {len(problems) - 8} autre(s) problème(s)")
            messagebox.showwarning(_TITLE, "Le journal n'est pas encore complet :\n\n"
                                   + "\n".join(lines))
            first = problems[0][0]
            if first in self.journal.pages:
                self._refresh_list(select=self.journal.pages.index(first))
            return

        self._busy = True
        self.generate_btn.state(["disabled"])
        self.progress.pack(side="left", padx=(12, 0), before=self.status)
        self.progress.start(12)
        self.set_status("Génération en cours…")
        threading.Thread(target=self._generate_worker, daemon=True).start()
        self.after(100, self._poll_events)

    def _generate_worker(self) -> None:
        """Tourne en arrière-plan : la fenêtre reste utilisable pendant la génération."""
        warnings = io.StringIO()
        try:
            with contextlib.redirect_stderr(warnings):
                pdf = self.journal.generate(progress=lambda m: self._events.put(("step", m)))
            self._events.put(("done", (pdf, warnings.getvalue())))
        except FichierOccupe as exc:  # PDF / PowerPoint précédent ouvert
            self._events.put(("error", str(exc)))
        except PermissionError:
            self._events.put(("error", "Impossible d'écrire le journal : le PDF ou le "
                              "PowerPoint est probablement ouvert. Fermez-le, puis "
                              "relancez la génération."))
        except (ValueError, FileNotFoundError, OSError) as exc:
            self._events.put(("error", str(exc)))
        except Exception as exc:  # erreur imprévue : on affiche tout
            self._events.put(("error", f"Erreur inattendue : {exc!r}"))

    def _poll_events(self) -> None:
        while True:
            try:
                kind, payload = self._events.get_nowait()
            except queue.Empty:
                break
            if kind == "step":
                self.set_status(payload)
            else:
                self._finish(kind, payload)
                return
        self.after(100, self._poll_events)

    def _finish(self, kind: str, payload) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.pack_forget()
        self.generate_btn.state(["!disabled"])
        self._update_open_buttons()
        if kind == "error":
            self.set_status("❌ Le journal n'a pas été généré.")
            messagebox.showerror(_TITLE, payload)
            return
        pdf, warnings = payload
        self.set_status(f"✅ Journal créé : {pdf.name} et {pdf.with_suffix('.pptx').name}")
        notes = [line.strip("⚠️ ").strip() for line in warnings.splitlines() if line.strip()]
        text = "Le journal est prêt (PDF à imprimer + PowerPoint modifiable)."
        if notes:
            text += "\n\nÀ vérifier :\n" + "\n".join(f"• {n}" for n in notes[:10])
        if messagebox.askyesno(_TITLE, text + "\n\nOuvrir le PDF maintenant ?"):
            self._open(pdf)

    def _update_open_buttons(self) -> None:
        exists = self.journal is not None and self.journal.pdf_path.is_file()
        for child in self.open_buttons.winfo_children():
            child.state(["!disabled"] if exists else ["disabled"])

    def _open(self, path: Path) -> None:
        if path.exists():
            open_with_system(path)

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def on_close(self) -> None:
        if self._busy and not messagebox.askyesno(
                _TITLE, "La génération est en cours. Quitter quand même ?"):
            return
        self._save_current()
        self.destroy()


def main() -> None:
    """Point d'entrée de l'application."""
    if sys.platform == "win32":
        # Texte net sur les écrans haute résolution de Windows.
        with contextlib.suppress(Exception):
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    journal_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    App(journal_dir).mainloop()


if __name__ == "__main__":
    main()
