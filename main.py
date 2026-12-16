#!/usr/bin/env python3
"""Start the Arc Raiders map-conditions desktop app."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        from arc_conditions.ui import main as run_app
    except ImportError as exc:  # pragma: no cover - depends on the system Tk install
        print(
            "Could not start the app: tkinter is not available in this Python "
            f"installation ({exc}).\nInstall your distribution's Tk package "
            "(e.g. python3-tk) and try again.",
            file=sys.stderr,
        )
        return 1
    run_app()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
