"""
Packaged application entry point.

GUI by default (double-click / no arguments); every existing CLI command is
preserved when arguments are supplied.

    undeletion-ai                 -> desktop GUI
    undeletion-ai recover img out -> Typer CLI
"""

from __future__ import annotations

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


def main() -> None:
    if len(sys.argv) > 1:
        from src.cli import app

        app()
        return

    from src.gui.main_window import launch

    launch()


if __name__ == "__main__":
    main()
