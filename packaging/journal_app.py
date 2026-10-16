"""Point d'entrée de l'application empaquetée « Journal de classe.exe ».

- sans argument : ouvre la fenêtre (cas normal, double-clic) ;
- ``--generer DOSSIER`` : génère le journal de ce dossier sans fenêtre, puis
  quitte (code 0 si le PDF a été créé). Sert à vérifier automatiquement l'exe
  après sa construction.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _generate_headless(folder: str) -> int:
    import contextlib
    import io

    from journal import resources
    from journal.cli import run
    from journal.imaging import saliency

    root = Path(folder).resolve()
    log = root / "generation.log"
    warnings = io.StringIO()  # l'exe n'a pas de console : tout va dans le journal
    try:
        with contextlib.redirect_stderr(warnings):
            pdf = run(paths=[root], out_path=root / "journal.pdf",
                      config_dir=resources.config_dir())
        status, code = f"OK {pdf}", 0
    except Exception as exc:
        status, code = f"ERREUR {exc!r}", 1
    faces = "oui" if saliency.CV2_AVAILABLE else "NON"
    log.write_text(f"{status}\nDetection des visages : {faces}\n{warnings.getvalue()}",
                   encoding="utf-8")
    return code


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--generer":
        raise SystemExit(_generate_headless(sys.argv[2]))
    from journal.gui import main

    main()
