"""Entry point shipped inside the BrewKeller Windows Portable ZIP (`app/run_portable.py`)."""

from __future__ import annotations

import sys
from pathlib import Path


def _main() -> int:
    app_dir = Path(__file__).resolve().parent
    portable_root = app_dir.parent
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))

    from brewkeller.desktop_launcher import main

    return main(default_root=portable_root)


if __name__ == "__main__":
    raise SystemExit(_main())
