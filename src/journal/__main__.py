"""Permet ``python -m journal …`` en déléguant au CLI."""

from __future__ import annotations

import sys

from journal.cli import main

if __name__ == "__main__":
    sys.exit(main())
