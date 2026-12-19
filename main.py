#!/usr/bin/env python3
"""Start the Arc Raiders conditions app, or manage its application-menu entry."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parent


def _launch_app() -> int:
    try:
        from arc_conditions.ui import main as run_app
    except ImportError as exc:  # pragma: no cover - depends on the system Tk install
        print(
            "Could not start the app: tkinter is not available in this Python "
            f"installation ({exc}).",
            file=sys.stderr,
        )
        print(
            "On Linux install your distribution's Tk package (e.g. python3-tk); "
            "on Windows use the python.org installer (which includes Tk).",
            file=sys.stderr,
        )
        return 1
    run_app()
    return 0


def _install_menu_entry() -> int:
    from arc_conditions import desktop

    root = None if getattr(sys, "frozen", False) else PROJECT_ROOT
    try:
        written = desktop.install_menu_entry(root=root)
    except OSError as exc:
        print(f"Could not install the menu entry: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(f"Installed {path}")
    if sys.platform.startswith("win"):
        print(
            f"“{desktop.APP_NAME}” should now be in your Start menu "
            "(open it and search for “Arc Raiders”)."
        )
    else:
        print(
            f"“{desktop.APP_NAME}” should now be in your application menu "
            "(KDE: open the launcher and search for “Arc Raiders”)."
        )
    return 0


def _uninstall_menu_entry() -> int:
    from arc_conditions import desktop

    removed = desktop.uninstall_menu_entry()
    if not removed:
        print("No menu entry was installed.")
        return 0
    for path in removed:
        print(f"Removed {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arc-raiders-conditions",
        description="ARC Raiders map conditions schedule and weekly trials planner.",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--install-menu-entry",
        action="store_true",
        help="install an application-menu entry for this user (Linux: .desktop file + icon; Windows: Start-Menu shortcut)",
    )
    group.add_argument(
        "--uninstall-menu-entry",
        action="store_true",
        help="remove the installed application-menu entry again",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.install_menu_entry:
        return _install_menu_entry()
    if args.uninstall_menu_entry:
        return _uninstall_menu_entry()
    return _launch_app()


if __name__ == "__main__":
    raise SystemExit(main())
