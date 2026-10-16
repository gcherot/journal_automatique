# -*- mode: python ; coding: utf-8 -*-
# Recette PyInstaller de l'application « Journal de classe ».
#
# Construction (depuis la racine du dépôt, après `pip install -e . pyinstaller`) :
#     pyinstaller packaging/journal.spec --noconfirm
# Résultat : dist/Journal de classe.exe (Windows) — un seul fichier, sans
# installation : il suffit de le copier et de double-cliquer dessus.
#
# Sous Windows, la construction est faite automatiquement par GitHub
# (.github/workflows/application-windows.yml).

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent  # racine du dépôt

datas = [
    (str(ROOT / "config"), "config"),          # page.toml, theme.toml
    (str(ROOT / "assets" / "fonts"), "assets/fonts"),
]
datas += collect_data_files("cv2")             # modèles de détection des visages
datas += collect_data_files("pptx")            # modèle PowerPoint vierge
datas += collect_data_files("reportlab")       # polices intégrées du PDF

a = Analysis(
    [str(ROOT / "packaging" / "journal_app.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=collect_submodules("journal")
    + ["pillow_heif", "PIL.ImageTk", "PIL._tkinter_finder"],  # vignettes dans la fenêtre
    excludes=["matplotlib", "scipy", "pandas", "IPython", "pytest", "skimage"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="Journal de classe",
    icon=str(ROOT / "packaging" / "icone.ico"),
    console=False,          # application à fenêtre : pas de terminal noir
    upx=False,              # UPX déclenche des faux positifs d'antivirus
)
