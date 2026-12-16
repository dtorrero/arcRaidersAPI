"""Arc Raiders map-conditions viewer (Python + tkinter).

Modules:
    core   – pure data logic (parsing, filtering, grouping, formatting)
    api    – HTTP access to arcraiders.com/external-api/map-conditions
    store  – JSON persistence for favorites, notes and preferences
    ui     – tkinter desktop interface
"""

__all__ = ["api", "core", "store", "ui"]
