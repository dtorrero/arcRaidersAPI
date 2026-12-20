"""Arc Raiders map conditions & weekly trials planner (Python + tkinter).

Modules:
    core          – pure data logic (parsing, filtering, grouping, formatting, trials)
    api           – HTTP access to the map-conditions and weekly-trials endpoints
    store         – JSON persistence for favorites, notes, trial links and preferences
    trial_images  – trial thumbnail download/cache + optional Pillow support
    desktop       – application-menu entry (Linux .desktop file / Windows shortcut)
    updates       – update check against GitHub Releases
    ui            – tkinter desktop interface
    windows       – Windows-only helpers (DPI/AppUserModelID, Start-Menu shortcut)
"""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "1.0.1"

__all__ = [
    "__version__",
    "api",
    "core",
    "desktop",
    "resource_path",
    "store",
    "trial_images",
    "updates",
    "ui",
    "windows",
]


def resource_path(*parts: str) -> Path:
    """Path to a bundled resource under ``arc_conditions/`` (works frozen too).

    Running from source the path is relative to this package.  When frozen by
    PyInstaller the assets live under ``sys._MEIPASS`` (in one-dir builds
    PyInstaller 6 points ``_MEIPASS`` at the ``_internal`` folder).
    """
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        candidate = base.joinpath("arc_conditions", *parts)
        if candidate.exists():
            return candidate
        fallback = base.joinpath(*parts)
        if fallback.exists():
            return fallback
        return candidate
    return Path(__file__).resolve().parent.joinpath(*parts)
