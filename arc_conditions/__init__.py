"""Arc Raiders map conditions & weekly trials planner (Python + tkinter).

Modules:
    core          – pure data logic (parsing, filtering, grouping, formatting, trials)
    api           – HTTP access to the map-conditions and weekly-trials endpoints
    store         – JSON persistence for favorites, notes, trial links and preferences
    trial_images  – trial thumbnail download/cache + optional Pillow support
    desktop       – KDE/GNOME application-menu entry (.desktop file + icon)
    ui            – tkinter desktop interface
"""

__all__ = ["api", "core", "desktop", "store", "trial_images", "ui"]
