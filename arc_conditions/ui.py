"""Tkinter desktop UI for the Arc Raiders map-conditions viewer."""

from __future__ import annotations

import dataclasses
import queue
import re
import threading
import tkinter as tk
import webbrowser
import tkinter.font as tkfont
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable, Mapping, Sequence

from . import api, core, resource_path, store, trial_images, updates, windows

COLORS = {
    "bg": "#14171d",
    "card": "#202534",
    "card_alt": "#191d29",
    "border": "#2f3648",
    "text": "#e8ebf2",
    "muted": "#98a1b3",
    "dim": "#5f6779",
    "accent": "#f6b03b",
    "major": "#d9534f",
    "minor": "#4d96d9",
    "live": "#3ecf8e",
    "ended": "#565e70",
    "danger": "#ef6a6a",
}

TAB_NAMES = ("live", "schedule", "saved", "trials", "summary")

# Summary tab: trial cards sit in one horizontal row; each card spends 20 px
# on card padding and 12 px on grid padx around its artwork.  The visible card
# artwork (opaque part of the 439×670 MetaForge canvas) is 400×586 for the
# standard template — using that aspect keeps every card the same height once
# fit_artwork_rgba() has trimmed and scaled the artwork.
SUMMARY_CARD_OVERHEAD = 32
SUMMARY_IMAGE_MIN_WIDTH = 84
SUMMARY_IMAGE_MAX_WIDTH = 220
SUMMARY_IMAGE_ASPECT = 586 / 400
SUMMARY_RESIZE_DELAY_MS = 150


def badge_style(kind: str) -> str:
    return "BadgeMajor.TLabel" if kind == "major" else "BadgeMinor.TLabel"


class ScrollFrame(ttk.Frame):
    """Vertically scrollable container; add children to ``self.body``."""

    # Rebuilt content is laid out over several <Configure> passes; keep
    # re-applying a restored offset until the layout has been stable this long.
    RESTORE_SETTLE_MS = 80

    def __init__(self, parent: tk.Misc, *, bg: str, **kwargs: Any) -> None:
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.body = ttk.Frame(self.canvas, style="Bg.TFrame")
        self._window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._on_body_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self._pending_offset: float | None = None
        self._restore_job: str | None = None
        self._apply_job: str | None = None

    def _on_body_configure(self, _event: Any = None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._apply_pending_offset()

    def _on_canvas_configure(self, event: Any) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def scroll_by(self, steps: int) -> None:
        self.canvas.yview_scroll(steps, "units")

    def scroll_offset(self) -> float:
        """Current vertical scroll offset in pixels from the top of the body."""
        return float(self.canvas.canvasy(0))

    def restore_offset(self, offset: float) -> None:
        """Scroll back to ``offset`` once rebuilt content has been laid out."""
        self._pending_offset = max(0.0, float(offset))
        self._arm_restore_settle()
        self._cancel_job("_apply_job")
        self._apply_job = self.after_idle(self._apply_from_idle)

    def destroy(self) -> None:
        self._cancel_job("_restore_job")
        self._cancel_job("_apply_job")
        super().destroy()

    def _apply_from_idle(self) -> None:
        self._apply_job = None
        self._apply_pending_offset()

    def _arm_restore_settle(self) -> None:
        self._cancel_job("_restore_job")
        self._restore_job = self.after(self.RESTORE_SETTLE_MS, self._finish_restore)

    def _finish_restore(self) -> None:
        self._restore_job = None
        self._pending_offset = None

    def _cancel_job(self, attribute: str) -> None:
        job = getattr(self, attribute)
        if job is None:
            return
        try:
            self.after_cancel(job)
        except (tk.TclError, ValueError):
            pass
        setattr(self, attribute, None)

    def _apply_pending_offset(self) -> None:
        if self._pending_offset is None:
            return
        region = self.canvas.bbox("all")
        if region is None:
            return
        total = float(region[3] - region[1])
        if total <= 0:
            return
        viewport = float(self.canvas.winfo_height())
        clamped = min(self._pending_offset, max(total - viewport, 0.0))
        self.canvas.yview_moveto(clamped / total)
        self._arm_restore_settle()


class NoteDialog(tk.Toplevel):
    """Modal note editor for one map + condition pair."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        heading: str,
        badge_text: str,
        badge_style_name: str,
        initial: str,
        on_save: Callable[[str], None],
        on_delete: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self._on_save = on_save
        self._on_delete = on_delete
        self.title("Note")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.minsize(440, 260)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self._font = tkfont.nametofont("TkDefaultFont").copy()
        self._font.configure(size=10)

        top = ttk.Frame(self, padding=(14, 12, 14, 4))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text=badge_text, style=badge_style_name).pack(side="left")
        ttk.Label(top, text=heading, style="Section.TLabel").pack(side="left", padx=(8, 0))

        self._text = tk.Text(
            self,
            height=8,
            wrap="word",
            bg=COLORS["card"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
            padx=8,
            pady=8,
            font=self._font,
        )
        self._text.grid(row=1, column=0, sticky="nsew", padx=14, pady=6)
        self._text.insert("1.0", initial)

        bottom = ttk.Frame(self, padding=(14, 4, 14, 12))
        bottom.grid(row=2, column=0, sticky="ew")
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self._save).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=self._cancel).pack(side="right", padx=(0, 6))
        ttk.Button(bottom, text="Delete note", command=self._delete).pack(side="left")

        self.bind("<Escape>", lambda _event: self._cancel())
        self.bind("<Control-Return>", lambda _event: self._save())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._activate_job: str | None = self.after(10, self._activate)

    def _activate(self) -> None:
        self._activate_job = None
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self._text.focus_set()

    def _save(self) -> None:
        text = self._text.get("1.0", "end-1c")
        callback = self._on_save
        self._close()
        callback(text)

    def _delete(self) -> None:
        callback = self._on_delete
        self._close()
        callback()

    def _cancel(self) -> None:
        self._close()

    def _close(self) -> None:
        if self._activate_job is not None:
            try:
                self.after_cancel(self._activate_job)
            except (tk.TclError, ValueError):
                pass
            self._activate_job = None
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class PointsDialog(tk.Toplevel):
    """Modal editor for the current points of one weekly trial."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        heading: str,
        subheading: str = "",
        initial: int = 0,
        on_save: Callable[[int], None],
        on_clear: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self._on_save = on_save
        self._on_clear = on_clear
        self._activate_job: str | None = None
        self.title("Points")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.minsize(420, 210)
        self.columnconfigure(0, weight=1)

        top = ttk.Frame(self, padding=(14, 12, 14, 4))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            top, text=heading, style="Section.TLabel", wraplength=440, justify="left"
        ).pack(anchor="w")
        if subheading:
            ttk.Label(
                top, text=subheading, style="Muted.TLabel", wraplength=440, justify="left"
            ).pack(anchor="w", pady=(2, 0))

        entry_row = ttk.Frame(self, padding=(14, 8, 14, 2))
        entry_row.grid(row=1, column=0, sticky="ew")
        ttk.Label(entry_row, text="Current points", style="Muted.TLabel").pack(
            side="left", padx=(0, 8)
        )
        self._entry_var = tk.StringVar(value=str(int(initial)) if initial else "0")
        self._entry = ttk.Entry(entry_row, textvariable=self._entry_var, width=14)
        self._entry.pack(side="left")
        ttk.Label(entry_row, text="e.g. 1750", style="Muted.TLabel").pack(
            side="left", padx=(8, 0)
        )

        self._error_var = tk.StringVar()
        ttk.Label(
            self,
            textvariable=self._error_var,
            style="Error.TLabel",
            wraplength=440,
            justify="left",
        ).grid(row=2, column=0, sticky="w", padx=14, pady=(4, 0))

        bottom = ttk.Frame(self, padding=(14, 10, 14, 12))
        bottom.grid(row=3, column=0, sticky="ew")
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self._save).pack(
            side="right"
        )
        ttk.Button(bottom, text="Cancel", command=self._cancel).pack(
            side="right", padx=(0, 6)
        )
        ttk.Button(bottom, text="Clear", command=self._clear).pack(side="left")

        self.bind("<Return>", lambda _event: self._save())
        self.bind("<KP_Enter>", lambda _event: self._save())
        self.bind("<Escape>", lambda _event: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._activate_job = self.after(10, self._activate)

    @staticmethod
    def parse_points(text: str) -> int | None:
        """Parse a points entry (digits with optional commas/spaces); None if invalid."""
        cleaned = "".join(
            char for char in str(text) if char not in ", _"
        )
        if not cleaned or any(char not in "0123456789" for char in cleaned):
            return None
        return int(cleaned)

    def _activate(self) -> None:
        self._activate_job = None
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self._entry.focus_set()
        self._entry.select_range(0, "end")

    def _save(self) -> None:
        value = self.parse_points(self._entry_var.get())
        if value is None:
            self._error_var.set(
                "Enter a whole number of points, e.g. 1750 (commas are fine)."
            )
            return
        callback = self._on_save
        self._close()
        callback(value)

    def _clear(self) -> None:
        callback = self._on_clear
        self._close()
        callback()

    def _cancel(self) -> None:
        self._close()

    def _close(self) -> None:
        if self._activate_job is not None:
            try:
                self.after_cancel(self._activate_job)
            except (tk.TclError, ValueError):
                pass
            self._activate_job = None
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class TrialRuleDialog(tk.Toplevel):
    """Modal editor for one trial's map / condition rules.

    A rule with only a map matches every occurrence on that map, one with only a
    condition matches that condition on every map, and a rule with both requires
    both. Matching schedule slots show the trial automatically.
    """

    ANY_MAP = "Any map"
    ANY_CONDITION = "Any condition"

    def __init__(
        self,
        parent: tk.Misc,
        *,
        heading: str,
        subheading: str = "",
        maps: Sequence[str] = (),
        conditions: Sequence[str] = (),
        rules: Sequence[Mapping[str, Any]] = (),
        initial_map: str = "",
        initial_condition: str = "",
        on_add: Callable[[dict[str, str]], None],
        on_remove: Callable[[dict[str, str]], None],
        on_clear: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self._on_add = on_add
        self._on_remove = on_remove
        self._on_clear = on_clear
        self._activate_job: str | None = None
        self._maps = list(maps)
        self._conditions = list(conditions)
        self._rules: list[dict[str, str]] = [
            rule
            for rule in (core.normalize_trial_rule(item) for item in rules)
            if rule is not None
        ]
        self.title("Condition rules")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.minsize(560, 320)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        top = ttk.Frame(self, padding=(14, 12, 14, 4))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            top, text=heading, style="Section.TLabel", wraplength=540, justify="left"
        ).pack(anchor="w")
        ttk.Label(
            top,
            text=subheading
            or (
                "Assign a map, a condition or both. Matching schedule slots show "
                "this trial automatically."
            ),
            style="Muted.TLabel",
            wraplength=540,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        picker = ttk.Frame(self, padding=(14, 6, 14, 2))
        picker.grid(row=1, column=0, sticky="ew")
        ttk.Label(picker, text="Map", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self._map_var = tk.StringVar(
            value=initial_map if initial_map in self._maps else self.ANY_MAP
        )
        self._map_box = ttk.Combobox(
            picker,
            textvariable=self._map_var,
            values=[self.ANY_MAP, *self._maps],
            state="readonly",
            width=22,
        )
        self._map_box.pack(side="left")
        self._map_box.bind("<<ComboboxSelected>>", self._on_pick)
        ttk.Label(picker, text="Condition", style="Muted.TLabel").pack(
            side="left", padx=(12, 6)
        )
        self._condition_var = tk.StringVar(
            value=initial_condition
            if initial_condition in self._conditions
            else self.ANY_CONDITION
        )
        self._condition_box = ttk.Combobox(
            picker,
            textvariable=self._condition_var,
            values=[self.ANY_CONDITION, *self._conditions],
            state="readonly",
            width=24,
        )
        self._condition_box.pack(side="left")
        self._condition_box.bind("<<ComboboxSelected>>", self._on_pick)
        self._add_button = ttk.Button(
            picker, text="Add rule", style="Accent.TButton", command=self._add
        )
        self._add_button.pack(side="left", padx=(12, 0))

        self._hint_var = tk.StringVar()
        ttk.Label(
            self,
            textvariable=self._hint_var,
            style="Muted.TLabel",
            wraplength=540,
            justify="left",
        ).grid(row=2, column=0, sticky="w", padx=14, pady=(4, 2))

        list_wrapper = ttk.Frame(self, padding=(14, 2, 14, 2))
        list_wrapper.grid(row=3, column=0, sticky="nsew")
        list_wrapper.rowconfigure(0, weight=1)
        list_wrapper.columnconfigure(0, weight=1)
        self._scroll = ScrollFrame(list_wrapper, bg=COLORS["bg"])
        self._scroll.grid(row=0, column=0, sticky="nsew")
        self._rules_frame = ttk.Frame(self._scroll.body, style="Bg.TFrame")
        self._rules_frame.pack(fill="x")
        self._render_rules()

        bottom = ttk.Frame(self, padding=(14, 6, 14, 12))
        bottom.grid(row=4, column=0, sticky="ew")
        ttk.Button(bottom, text="Close", command=self._close).pack(side="right")
        ttk.Button(bottom, text="Clear rules", command=self._clear).pack(side="left")

        self.bind("<Escape>", lambda _event: self._close())
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._sync_add_button()
        self._activate_job = self.after(10, self._activate)

    def _activate(self) -> None:
        self._activate_job = None
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _on_pick(self, _event: Any = None) -> None:
        self._sync_add_button()

    def selected_rule(self) -> dict[str, str] | None:
        """The rule currently chosen in the two comboboxes (or ``None``)."""
        return core.normalize_trial_rule(
            {
                "map": "" if self._map_var.get() == self.ANY_MAP else self._map_var.get(),
                "condition": (
                    ""
                    if self._condition_var.get() == self.ANY_CONDITION
                    else self._condition_var.get()
                ),
            }
        )

    def _sync_add_button(self) -> None:
        rule = self.selected_rule()
        if rule is None:
            self._add_button.state(["disabled"])
            self._hint_var.set("Pick a map and/or a condition to add a rule.")
            return
        if rule in self._rules:
            self._add_button.state(["disabled"])
            self._hint_var.set("This rule is already assigned.")
            return
        self._add_button.state(["!disabled"])
        self._hint_var.set("Leaving one on “Any …” matches every map / condition.")

    def _add(self) -> None:
        rule = self.selected_rule()
        if rule is None or rule in self._rules:
            return
        self._on_add(rule)
        self._rules.append(rule)
        self._rules.sort(
            key=lambda item: (item["map"].casefold(), item["condition"].casefold())
        )
        self._render_rules()
        self._sync_add_button()

    def _remove(self, rule: Mapping[str, Any]) -> None:
        normalized = core.normalize_trial_rule(rule)
        if normalized is None or normalized not in self._rules:
            return
        self._on_remove(normalized)
        self._rules = [item for item in self._rules if item != normalized]
        self._render_rules()
        self._sync_add_button()

    def _clear(self) -> None:
        if not self._rules:
            return
        self._on_clear()
        self._rules = []
        self._render_rules()
        self._sync_add_button()

    def _render_rules(self) -> None:
        for child in self._rules_frame.winfo_children():
            child.destroy()
        if not self._rules:
            ttk.Label(
                self._rules_frame,
                text="No condition rules yet — pick a map and/or condition above.",
                style="Muted.TLabel",
            ).pack(anchor="w", pady=6)
            return
        for rule in self._rules:
            row = ttk.Frame(self._rules_frame, style="Card.TFrame", padding=(8, 4))
            row.pack(fill="x", pady=2)
            ttk.Label(
                row, text=core.format_trial_rule(rule), style="Card.TLabel"
            ).pack(side="left")
            ttk.Button(
                row,
                text="✕",
                width=3,
                style="Card.TButton",
                command=lambda item=rule: self._remove(item),
                takefocus=False,
            ).pack(side="right")

    def _close(self) -> None:
        if self._activate_job is not None:
            try:
                self.after_cancel(self._activate_job)
            except (tk.TclError, ValueError):
                pass
            self._activate_job = None
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class CheckPickerDialog(tk.Toplevel):
    """Modal checklist picker used for trial <-> event linking.

    ``rows`` holds ``(key, label, checked)`` items; a ``None`` key renders as a
    section header. ``on_apply`` receives the set of ticked keys.  With
    ``groups`` (group id, label, default checked) and ``row_groups`` (row key
    -> group id), a checkbox per group filters which rows are listed; ticked
    state is kept for rows hidden by an unticked group.
    """

    def __init__(
        self,
        parent: tk.Misc,
        *,
        heading: str,
        subheading: str = "",
        rows: list[tuple[str | None, str, bool | None]],
        on_apply: Callable[[set[str]], None],
        apply_text: str = "Apply",
        searchable: bool = False,
        select_all: bool = False,
        empty_text: str = "Nothing to select.",
        groups: Sequence[tuple[str, str, bool]] | None = None,
        row_groups: dict[str, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_apply = on_apply
        self._rows = rows
        self._empty_text = empty_text
        self._groups: list[tuple[str, str, bool]] = list(groups or ())
        self._row_groups: dict[str, str] = dict(row_groups or {})
        self._group_vars: dict[str, tk.BooleanVar] = {
            group_id: tk.BooleanVar(value=bool(checked))
            for group_id, _label, checked in self._groups
        }
        self._vars: dict[str, tk.BooleanVar] = {
            key: tk.BooleanVar(value=bool(checked))
            for key, _label, checked in rows
            if key is not None
        }
        self._search_var = tk.StringVar()
        self._search_text = ""
        self._search_job: str | None = None
        self._activate_job: str | None = None
        self._select_all_enabled = select_all
        self._visible_keys: list[str] = []
        self._bulk = False
        self._select_all_var = tk.BooleanVar(value=False)
        self._select_all_button: ttk.Checkbutton | None = None
        if select_all:
            for var in self._vars.values():
                var.trace_add("write", self._on_var_changed)
        self.title(heading[:60] or "Select")
        self.configure(bg=COLORS["bg"])
        self.transient(parent)
        self.minsize(540, 380)
        self.columnconfigure(0, weight=1)

        top = ttk.Frame(self, padding=(14, 12, 14, 4))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            top, text=heading, style="Section.TLabel", wraplength=540, justify="left"
        ).pack(anchor="w")
        if subheading:
            ttk.Label(
                top, text=subheading, style="Muted.TLabel", wraplength=540, justify="left"
            ).pack(anchor="w", pady=(2, 0))

        row_index = 1
        if self._groups:
            group_row = ttk.Frame(self, padding=(14, 2, 14, 2))
            group_row.grid(row=row_index, column=0, sticky="ew")
            ttk.Label(group_row, text="Regions", style="Muted.TLabel").pack(
                side="left", padx=(0, 8)
            )
            for group_id, label, _checked in self._groups:
                ttk.Checkbutton(
                    group_row,
                    text=label,
                    variable=self._group_vars[group_id],
                    style="Small.TCheckbutton",
                    command=self._on_group_toggled,
                ).pack(side="left", padx=(0, 10))
            row_index += 1

        self._search_entry: ttk.Entry | None = None
        if searchable:
            search_row = ttk.Frame(self, padding=(14, 4, 14, 4))
            search_row.grid(row=row_index, column=0, sticky="ew")
            ttk.Label(search_row, text="Search", style="Muted.TLabel").pack(
                side="left", padx=(0, 6)
            )
            self._search_entry = ttk.Entry(search_row, textvariable=self._search_var)
            self._search_entry.pack(side="left", fill="x", expand=True)
            self._search_var.trace_add("write", self._on_search_changed)
            row_index += 1

        if select_all:
            select_row = ttk.Frame(self, padding=(14, 0, 14, 2))
            select_row.grid(row=row_index, column=0, sticky="ew")
            self._select_all_button = ttk.Checkbutton(
                select_row,
                text="Select all shown",
                variable=self._select_all_var,
                command=self._on_select_all_toggled,
            )
            self._select_all_button.pack(side="left")
            row_index += 1

        list_wrapper = ttk.Frame(self, padding=(14, 2, 14, 2))
        list_wrapper.grid(row=row_index, column=0, sticky="nsew")
        list_wrapper.rowconfigure(0, weight=1)
        list_wrapper.columnconfigure(0, weight=1)
        self.rowconfigure(row_index, weight=1)
        self._scroll = ScrollFrame(list_wrapper, bg=COLORS["bg"])
        self._scroll.grid(row=0, column=0, sticky="nsew")
        self._populate("")

        bottom = ttk.Frame(self, padding=(14, 6, 14, 12))
        bottom.grid(row=row_index + 1, column=0, sticky="ew")
        ttk.Button(
            bottom, text=apply_text, style="Accent.TButton", command=self._apply
        ).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=self._cancel).pack(
            side="right", padx=(0, 6)
        )

        self.bind("<Escape>", lambda _event: self._cancel())
        self.bind("<Control-Return>", lambda _event: self._apply())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._activate_job = self.after(10, self._activate)

    def _populate(self, query: str) -> None:
        content = self._scroll.body
        for child in content.winfo_children():
            child.destroy()
        self._visible_keys = []
        if not self._rows:
            ttk.Label(
                content, text=self._empty_text, style="Empty.TLabel"
            ).pack(anchor="w", padx=4, pady=10)
            self._sync_select_all()
            return
        shown = 0
        if not self._groups:
            shown = self._populate_rows(content, self._rows, query)
        else:
            ungrouped = [
                row
                for row in self._rows
                if row[0] is None or row[0] not in self._row_groups
            ]
            shown += self._populate_rows(content, ungrouped, query)
            for group_id, label, _checked in self._groups:
                if not self._group_enabled(group_id):
                    continue
                group_rows = [
                    row
                    for row in self._rows
                    if row[0] is not None
                    and self._row_groups.get(row[0]) == group_id
                ]
                if not any(
                    self._row_label_matches(row[1], query) for row in group_rows
                ):
                    continue
                ttk.Label(content, text=label.upper(), style="Heading.TLabel").pack(
                    anchor="w", pady=(10, 2)
                )
                shown += self._populate_rows(content, group_rows, query)
        if shown == 0:
            ttk.Label(
                content, text="No entries match the search.", style="Empty.TLabel"
            ).pack(anchor="w", padx=4, pady=10)
        self._sync_select_all()

    @staticmethod
    def _row_label_matches(label: str, query: str) -> bool:
        return not query or query in label.casefold()

    def _populate_rows(
        self,
        content: tk.Misc,
        rows: list[tuple[str | None, str, bool | None]],
        query: str,
    ) -> int:
        shown = 0
        for key, label, _checked in rows:
            if key is None:
                if query:
                    continue
                ttk.Label(content, text=label, style="Heading.TLabel").pack(
                    anchor="w", pady=(10, 2)
                )
                continue
            if not self._row_label_matches(label, query):
                continue
            shown += 1
            self._visible_keys.append(key)
            ttk.Checkbutton(
                content, text=label, variable=self._vars[key], style="Small.TCheckbutton"
            ).pack(anchor="w")
        return shown

    def _group_enabled(self, group_id: str) -> bool:
        var = self._group_vars.get(group_id)
        return True if var is None else bool(var.get())

    def _on_group_toggled(self) -> None:
        query = self._search_var.get().strip().casefold()
        self._search_text = query
        self._populate(query)

    def _sync_select_all(self) -> None:
        if not self._select_all_enabled or self._select_all_button is None:
            return
        total = len(self._visible_keys)
        selected = sum(1 for key in self._visible_keys if self._vars[key].get())
        self._select_all_button.configure(text=f"Select all shown ({total})")
        if total == 0:
            self._select_all_button.state(["disabled"])
            self._select_all_var.set(False)
        else:
            self._select_all_button.state(["!disabled"])
            self._select_all_var.set(selected == total)

    def _on_select_all_toggled(self) -> None:
        value = bool(self._select_all_var.get())
        self._bulk = True
        try:
            for key in self._visible_keys:
                self._vars[key].set(value)
        finally:
            self._bulk = False
        self._sync_select_all()

    def _on_var_changed(self, *_args: Any) -> None:
        if self._bulk:
            return
        self._sync_select_all()

    def _activate(self) -> None:
        self._activate_job = None
        try:
            self.grab_set()
        except tk.TclError:
            pass
        if self._search_entry is not None:
            self._search_entry.focus_set()

    def _on_search_changed(self, *_args: Any) -> None:
        if self._search_job is not None:
            try:
                self.after_cancel(self._search_job)
            except ValueError:
                pass
        self._search_job = self.after(150, self._apply_search)

    def _apply_search(self) -> None:
        if self._search_job is not None:
            try:
                self.after_cancel(self._search_job)
            except (tk.TclError, ValueError):
                pass
            self._search_job = None
        query = self._search_var.get().strip().casefold()
        if query == self._search_text:
            return
        self._search_text = query
        self._populate(query)

    def _apply(self) -> None:
        selected = {key for key, var in self._vars.items() if var.get()}
        callback = self._on_apply
        self._close()
        callback(selected)

    def _cancel(self) -> None:
        self._close()

    def _close(self) -> None:
        for job in (self._search_job, self._activate_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except (tk.TclError, ValueError):
                    pass
        self._search_job = None
        self._activate_job = None
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class App(tk.Tk):
    """Main application window."""

    # Map conditions rotate on the hour, so the automatic refresh is aligned to
    # the next UTC top-of-hour instead of polling on a fixed interval.  The
    # upstream endpoint serves ``cache-control: max-age=60``, so waiting a few
    # seconds past the boundary avoids receiving the previous hour's payload.
    HOUR_REFRESH_GRACE_SECONDS = 5
    # A failed automatic refresh retries sooner than the next hour boundary.
    RETRY_REFRESH_SECONDS = 60

    @staticmethod
    def _initial_window_geometry(
        screen_width: int, screen_height: int
    ) -> tuple[int, int, int, int]:
        """Startup ``(width, height, min_width, min_height)`` that fits the screen."""
        default_width, default_height = 1300, 900
        min_width, min_height = 1020, 640
        if screen_width >= default_width and screen_height >= default_height:
            width, height = default_width, default_height
        else:
            width = min(default_width, max(640, int(screen_width) - 60))
            height = min(default_height, max(480, int(screen_height) - 90))
        return width, height, min(min_width, width), min(min_height, height)

    def __init__(
        self,
        *,
        fetcher: Callable[..., dict[str, Any]] | None = None,
        trials_fetcher: Callable[..., dict[str, Any]] | None = None,
        autostart: bool = True,
    ) -> None:
        # Windows: per-monitor DPI awareness + taskbar AppUserModelID (no-op elsewhere).
        windows.configure_process()
        # A unique WM_CLASS keeps the window from being matched to the desktop
        # entries of other Tk apps (Tk's default class is the generic "Tk").
        super().__init__(baseName="arcraiders-conditions", className="arcraiders-conditions")
        self.title("Arc Raiders · Map Conditions")
        if windows.is_windows():
            # Small screens / high-DPI laptops: keep the startup window on-screen.
            width, height, min_width, min_height = self._initial_window_geometry(
                self.winfo_screenwidth(), self.winfo_screenheight()
            )
            self.geometry(f"{width}x{height}")
            self.minsize(min_width, min_height)
        else:
            self.geometry("1300x900")
            self.minsize(1020, 640)
        self.configure(bg=COLORS["bg"])
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        self._icon_images: list[tk.PhotoImage] = []
        self._set_window_icon()

        self._fetcher = fetcher or api.fetch_conditions
        self._trials_fetcher = trials_fetcher or api.fetch_trials
        self._state = store.load_state()
        self._favorites: set[str] = set(self._state["favorites"])
        self._favorite_regions: dict[str, str] = dict(
            self._state.get("favorite_regions") or {}
        )
        self._notes: dict[str, str] = dict(self._state["notes"])
        self._trial_links: dict[str, dict[str, Any]] = dict(self._state.get("trial_links") or {})
        # Trials tab: planned events are live-only by default; these tokens
        # remember which (trial id, "upcoming"|"past") groups the user expanded.
        self._trial_event_expanded: set[tuple[str, str]] = set()
        self._trial_points: dict[str, int] = dict(self._state.get("trial_points") or {})
        self._trials_feed: core.TrialFeed | None = None
        self._trials_error: str | None = None
        self._photo_cache = trial_images.PhotoCache()
        self._trial_week_key: str | None = None
        self._trial_weeks: list[core.TrialWeek] = []
        self._trial_week_var = tk.StringVar()
        self._summary_image_labels: dict[str, ttk.Label] = {}
        self._summary_grid: ttk.Frame | None = None
        self._summary_rendered_width = 0
        self._summary_resize_job: str | None = None
        self._filters = core.Filters.from_dict(self._state["filters"])
        stored_region = self._state.get("region")
        self._region = stored_region if stored_region in core.REGIONS else core.guess_region()

        self._payload: dict[str, Any] | None = None
        self._occurrences: list[core.Occurrence] = []
        self._region_occurrences: dict[str, list[core.Occurrence]] = {}
        self._occurrence_index: dict[str, tuple[str, core.Occurrence]] = {}
        self._pair_kinds: dict[str, str] = {}
        self._last_updated: datetime | None = None
        self._last_error: str | None = None
        self._save_error: str | None = None
        self._loading = False
        self._refresh_at: datetime = self._next_refresh_at(self._now())
        self._status_snapshot: dict[str, str] = {}

        self._tick_updaters: dict[str, list[Callable[[], None]]] = {
            name: [] for name in TAB_NAMES
        }
        self._star_buttons: dict[str, list[ttk.Button]] = {}
        self._dirty = {name: True for name in TAB_NAMES}
        self._current_tab = "live"
        self._search_job: str | None = None
        self._header: ttk.Frame | None = None
        self._skipped_update: str | None = self._state.get("skipped_update")
        self._update_queue: queue.Queue[updates.UpdateInfo | None] = queue.Queue()
        self._update_poll_job: str | None = None
        self._update_banner: ttk.Frame | None = None
        self._update_available: updates.UpdateInfo | None = None

        self._fetch_queue: queue.Queue[
            tuple[
                dict[str, Any] | None,
                str | None,
                dict[str, Any] | None,
                str | None,
            ]
        ] = queue.Queue()
        self._map_names: list[str] = []
        self._cond_names: list[str] = []
        self._map_vars: dict[str, tk.BooleanVar] = {}
        self._cond_vars: dict[str, tk.BooleanVar] = {}
        self._choices_built = False

        self._configure_styles()
        self._build_header()
        self._build_sidebar()
        self._build_notebook()
        self._build_footer()
        self._install_mousewheel()
        self._bind_keys()
        self._region_var.set(core.REGION_LABELS.get(self._region, self._region))
        self._sync_filter_widgets()
        self._update_status()
        self._update_footer()
        self._render_active()

        if autostart:
            self.after(50, self._startup)

    def destroy(self) -> None:
        for attribute in ("_summary_resize_job", "_search_job", "_update_poll_job"):
            job = getattr(self, attribute, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except (tk.TclError, ValueError):
                    pass
                setattr(self, attribute, None)
        super().destroy()


    # ------------------------------------------------------------------ setup

    def _set_window_icon(self) -> None:
        icon_path = resource_path("assets", "icon.png")
        if not icon_path.exists():
            return
        try:
            base = tk.PhotoImage(file=str(icon_path))
        except tk.TclError:
            return
        images = [base]
        for factor in (2, 4):
            if base.width() // factor >= 16:
                images.append(base.subsample(factor, factor))
        try:
            self.iconphoto(True, *images)
        except tk.TclError:
            return
        self._icon_images = images

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        family = tkfont.nametofont("TkDefaultFont").actual("family")
        self._font_base = tkfont.Font(family=family, size=10)
        self._font_small = tkfont.Font(family=family, size=9)
        self._font_bold = tkfont.Font(family=family, size=10, weight="bold")
        self._font_section = tkfont.Font(family=family, size=11, weight="bold")
        self._font_title = tkfont.Font(family=family, size=15, weight="bold")
        self._font_day = tkfont.Font(family=family, size=13, weight="bold")

        style.configure(
            ".",
            background=COLORS["bg"],
            foreground=COLORS["text"],
            fieldbackground=COLORS["card"],
            bordercolor=COLORS["border"],
            darkcolor=COLORS["bg"],
            lightcolor=COLORS["bg"],
            troughcolor=COLORS["bg"],
            focuscolor=COLORS["accent"],
            font=self._font_base,
        )
        style.configure("TFrame", background=COLORS["bg"])
        style.configure("Bg.TFrame", background=COLORS["bg"])
        style.configure("Card.TFrame", background=COLORS["card"])

        style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"])
        style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=self._font_small)
        style.configure("Footer.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=self._font_small)
        style.configure("Error.TLabel", background=COLORS["bg"], foreground=COLORS["danger"], font=self._font_small)
        style.configure("Heading.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=self._font_small)
        style.configure("Title.TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=self._font_title)
        style.configure("Section.TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=self._font_section)
        style.configure("Empty.TLabel", background=COLORS["bg"], foreground=COLORS["muted"], font=self._font_base)
        style.configure("Day.TLabel", background=COLORS["bg"], foreground=COLORS["accent"], font=self._font_day)
        style.configure("Slot.TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=self._font_bold)
        style.configure("MapName.TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=self._font_section)
        style.configure("Card.TLabel", background=COLORS["card"], foreground=COLORS["text"])
        style.configure("CardTitle.TLabel", background=COLORS["card"], foreground=COLORS["text"], font=self._font_bold)
        style.configure("CardTitleDim.TLabel", background=COLORS["card"], foreground=COLORS["dim"], font=self._font_bold)
        style.configure("CardMuted.TLabel", background=COLORS["card"], foreground=COLORS["muted"], font=self._font_small)
        style.configure("CardMutedDim.TLabel", background=COLORS["card"], foreground=COLORS["dim"], font=self._font_small)
        style.configure("CardLive.TLabel", background=COLORS["card"], foreground=COLORS["live"], font=self._font_bold)
        style.configure("CardNote.TLabel", background=COLORS["card"], foreground=COLORS["accent"], font=self._font_small)

        style.configure("BadgeMajor.TLabel", background=COLORS["major"], foreground="#ffffff", font=self._font_small, padding=(6, 1))
        style.configure("BadgeMinor.TLabel", background=COLORS["minor"], foreground="#ffffff", font=self._font_small, padding=(6, 1))
        style.configure("BadgeLive.TLabel", background=COLORS["live"], foreground="#0f1a14", font=self._font_small, padding=(6, 1))
        style.configure("BadgeSoon.TLabel", background=COLORS["card_alt"], foreground=COLORS["muted"], font=self._font_small, padding=(6, 1))
        style.configure("BadgeEnded.TLabel", background=COLORS["ended"], foreground="#ffffff", font=self._font_small, padding=(6, 1))

        style.configure("TButton", background=COLORS["card"], foreground=COLORS["text"], bordercolor=COLORS["border"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], padding=(10, 4), relief="flat", font=self._font_base)
        style.map("TButton", background=[("active", COLORS["border"]), ("disabled", COLORS["card_alt"])], foreground=[("disabled", COLORS["dim"])])
        style.configure("Accent.TButton", background=COLORS["accent"], foreground="#1c1400", bordercolor=COLORS["accent"], lightcolor=COLORS["accent"], darkcolor=COLORS["accent"], font=self._font_bold)
        style.map("Accent.TButton", background=[("active", "#ffc65a")])
        style.configure("Card.TButton", background=COLORS["card"], foreground=COLORS["muted"], bordercolor=COLORS["border"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], padding=(8, 2), font=self._font_small)
        style.map("Card.TButton", background=[("active", COLORS["border"])], foreground=[("active", COLORS["text"])])
        style.configure("CardStar.TButton", background=COLORS["card"], foreground=COLORS["muted"], bordercolor=COLORS["border"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], padding=(8, 2), font=self._font_small)
        style.map("CardStar.TButton", background=[("active", COLORS["border"])], foreground=[("active", COLORS["text"])])
        style.configure("CardStarOn.TButton", background=COLORS["card"], foreground=COLORS["accent"], bordercolor=COLORS["border"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], padding=(8, 2), font=self._font_small)
        style.map("CardStarOn.TButton", background=[("active", COLORS["border"])])

        style.configure("TCheckbutton", background=COLORS["bg"], foreground=COLORS["text"], focuscolor=COLORS["bg"], indicatorcolor=COLORS["card"])
        style.map("TCheckbutton", background=[("active", COLORS["bg"])], indicatorcolor=[("selected", COLORS["accent"])], foreground=[("disabled", COLORS["dim"])])
        style.configure("Small.TCheckbutton", background=COLORS["bg"], foreground=COLORS["text"], focuscolor=COLORS["bg"], indicatorcolor=COLORS["card"], font=self._font_small, padding=(0, 0))
        style.map("Small.TCheckbutton", background=[("active", COLORS["bg"])], indicatorcolor=[("selected", COLORS["accent"])], foreground=[("disabled", COLORS["dim"])])
        style.configure("TRadiobutton", background=COLORS["bg"], foreground=COLORS["text"], focuscolor=COLORS["bg"], indicatorcolor=COLORS["card"])
        style.map("TRadiobutton", background=[("active", COLORS["bg"])], indicatorcolor=[("selected", COLORS["accent"])])
        style.configure("TLabelframe", background=COLORS["bg"], bordercolor=COLORS["border"], relief="solid")
        style.configure("TLabelframe.Label", background=COLORS["bg"], foreground=COLORS["muted"], font=self._font_small)

        style.configure("TNotebook", background=COLORS["bg"], bordercolor=COLORS["border"], tabmargins=(2, 6, 2, 0))
        style.configure("TNotebook.Tab", background=COLORS["card_alt"], foreground=COLORS["muted"], padding=(16, 6), font=self._font_bold)
        style.map("TNotebook.Tab", background=[("selected", COLORS["card"])], foreground=[("selected", COLORS["text"])])

        style.configure("TEntry", fieldbackground=COLORS["card"], foreground=COLORS["text"], insertcolor=COLORS["text"], bordercolor=COLORS["border"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], padding=4)
        style.configure("TCombobox", fieldbackground=COLORS["card"], background=COLORS["card"], foreground=COLORS["text"], arrowcolor=COLORS["text"], bordercolor=COLORS["border"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", COLORS["card"])], foreground=[("readonly", COLORS["text"])], selectbackground=[("readonly", COLORS["card"])], selectforeground=[("readonly", COLORS["text"])])
        self.option_add("*TCombobox*Listbox*Background", COLORS["card"])
        self.option_add("*TCombobox*Listbox*Foreground", COLORS["text"])
        self.option_add("*TCombobox*Listbox*selectBackground", COLORS["border"])
        self.option_add("*TCombobox*Listbox*selectForeground", COLORS["text"])

        style.configure("Live.Horizontal.TProgressbar", troughcolor=COLORS["card_alt"], background=COLORS["live"], bordercolor=COLORS["card"], lightcolor=COLORS["live"], darkcolor=COLORS["live"], thickness=8)
        style.configure("TScrollbar", background=COLORS["card"], troughcolor=COLORS["bg"], bordercolor=COLORS["bg"], arrowcolor=COLORS["muted"], lightcolor=COLORS["card"], darkcolor=COLORS["card"], gripcount=0)
        style.map("TScrollbar", background=[("active", COLORS["border"])])
        style.configure("UpdateBanner.TFrame", background=COLORS["accent"])
        style.configure(
            "UpdateBanner.TLabel",
            background=COLORS["accent"],
            foreground="#1c1400",
            font=self._font_bold,
        )

    def _build_header(self) -> None:
        header = ttk.Frame(self, padding=(16, 12, 16, 6))
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._header = header
        header.columnconfigure(0, weight=1)
        title_row = ttk.Frame(header)
        title_row.grid(row=0, column=0, sticky="ew")
        title_row.columnconfigure(0, weight=1)
        ttk.Label(title_row, text="Arc Raiders · Map Conditions", style="Title.TLabel").grid(row=0, column=0, sticky="w")

        controls = ttk.Frame(title_row)
        controls.grid(row=0, column=1, sticky="e")
        ttk.Label(controls, text="Region", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self._region_var = tk.StringVar()
        self._region_box = ttk.Combobox(
            controls,
            textvariable=self._region_var,
            values=[core.REGION_LABELS[name] for name in core.REGIONS],
            state="readonly",
            width=15,
        )
        self._region_box.pack(side="left")
        self._region_box.bind("<<ComboboxSelected>>", self._on_region_selected)
        ttk.Button(controls, text="⟳  Refresh", command=lambda: self.refresh(force=True)).pack(side="left", padx=(10, 0))

        self._status_var = tk.StringVar(value="Loading…")
        ttk.Label(header, textvariable=self._status_var, style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))

    def _build_footer(self) -> None:
        footer = ttk.Frame(self, padding=(14, 4, 14, 8))
        footer.grid(row=2, column=0, columnspan=2, sticky="ew")
        footer.columnconfigure(0, weight=1)
        self._horizon_var = tk.StringVar()
        self._error_var = tk.StringVar()
        ttk.Label(footer, textvariable=self._horizon_var, style="Footer.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(footer, textvariable=self._error_var, style="Error.TLabel").grid(row=0, column=1, sticky="e")

    def _build_sidebar(self) -> None:
        wrapper = ttk.Frame(self, padding=(12, 0, 6, 10))
        wrapper.grid(row=1, column=0, sticky="nsew")
        wrapper.rowconfigure(0, weight=1)
        wrapper.columnconfigure(0, minsize=352, weight=1)
        self._sidebar_scroll = ScrollFrame(wrapper, bg=COLORS["bg"])
        self._sidebar_scroll.grid(row=0, column=0, sticky="nsew")
        self._sidebar_scroll.canvas.configure(width=336)
        body = self._sidebar_scroll.body
        pad = 10

        ttk.Label(body, text="SEARCH", style="Heading.TLabel").pack(anchor="w", padx=pad, pady=(6, 2))
        search_row = ttk.Frame(body)
        search_row.pack(fill="x", padx=pad)
        self._search_var = tk.StringVar(value=self._filters.search)
        self._search_entry = ttk.Entry(search_row, textvariable=self._search_var)
        self._search_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(search_row, text="✕", width=3, command=self._clear_search).pack(side="left", padx=(4, 0))
        self._search_var.trace_add("write", self._on_search_typed)

        ttk.Label(body, text="TIME WINDOW", style="Heading.TLabel").pack(anchor="w", padx=pad, pady=(10, 2))
        self._window_var = tk.StringVar(value=self._filters.window)
        window_grid = ttk.Frame(body)
        window_grid.pack(fill="x", padx=pad)
        for index, (key, label) in enumerate(core.WINDOW_LABELS.items()):
            row, column = divmod(index, 2)
            ttk.Radiobutton(
                window_grid, text=label, value=key, variable=self._window_var,
                command=self._on_filter_widget_changed,
            ).grid(row=row, column=column, sticky="w")
        for column in (0, 1):
            window_grid.columnconfigure(column, weight=1, uniform="window")

        ttk.Label(body, text="CONDITION TYPE", style="Heading.TLabel").pack(anchor="w", padx=pad, pady=(10, 2))
        self._kind_var = tk.StringVar(value=self._filters.kind)
        kind_row = ttk.Frame(body)
        kind_row.pack(fill="x", padx=pad)
        for key, label in core.KIND_LABELS.items():
            ttk.Radiobutton(
                kind_row, text=label, value=key, variable=self._kind_var,
                command=self._on_filter_widget_changed,
            ).pack(side="left", padx=(0, 14))

        maps_head = ttk.Frame(body)
        maps_head.pack(fill="x", padx=pad, pady=(10, 2))
        ttk.Label(maps_head, text="MAPS", style="Heading.TLabel").pack(side="left")
        self._all_maps_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            maps_head, text="All", variable=self._all_maps_var, style="Small.TCheckbutton",
            command=lambda: self._on_all_toggled("maps"),
        ).pack(side="right")
        self._maps_frame = ttk.Frame(body)
        self._maps_frame.pack(fill="x", padx=pad)

        cond_head = ttk.Frame(body)
        cond_head.pack(fill="x", padx=pad, pady=(10, 2))
        ttk.Label(cond_head, text="CONDITIONS", style="Heading.TLabel").pack(side="left")
        self._all_conds_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            cond_head, text="All", variable=self._all_conds_var, style="Small.TCheckbutton",
            command=lambda: self._on_all_toggled("conditions"),
        ).pack(side="right")
        self._conds_frame = ttk.Frame(body)
        self._conds_frame.pack(fill="x", padx=pad)

        ttk.Label(body, text="REMEMBERED", style="Heading.TLabel").pack(anchor="w", padx=pad, pady=(10, 2))
        remembered_row = ttk.Frame(body)
        remembered_row.pack(fill="x", padx=pad)
        self._starred_only_var = tk.BooleanVar(value=self._filters.only_starred)
        ttk.Checkbutton(
            remembered_row, text="Only starred ★", variable=self._starred_only_var,
            command=self._on_filter_widget_changed,
        ).pack(side="left", padx=(0, 14))
        self._has_note_var = tk.BooleanVar(value=self._filters.has_note)
        ttk.Checkbutton(
            remembered_row, text="Has note ✎", variable=self._has_note_var,
            command=self._on_filter_widget_changed,
        ).pack(side="left")

        ttk.Button(body, text="Reset filters", command=self._reset_filters).pack(
            fill="x", padx=pad, pady=(12, 10)
        )

    def _build_notebook(self) -> None:
        container = ttk.Frame(self, padding=(4, 0, 12, 10))
        container.grid(row=1, column=1, sticky="nsew")
        container.rowconfigure(0, weight=1)
        container.columnconfigure(0, weight=1)
        self._notebook = ttk.Notebook(container)
        self._notebook.grid(row=0, column=0, sticky="nsew")

        self._live_scroll = ScrollFrame(self._notebook, bg=COLORS["bg"])
        self._notebook.add(self._live_scroll, text="Live now")
        self._schedule_scroll = ScrollFrame(self._notebook, bg=COLORS["bg"])
        self._notebook.add(self._schedule_scroll, text="Schedule")

        saved_page = ttk.Frame(self._notebook)
        saved_page.rowconfigure(0, weight=1)
        saved_page.columnconfigure(0, weight=1)
        self._saved_scroll = ScrollFrame(saved_page, bg=COLORS["bg"])
        self._saved_scroll.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Frame(saved_page, padding=(10, 8, 4, 2))
        bar.grid(row=1, column=0, sticky="ew")
        self._saved_count_var = tk.StringVar()
        ttk.Label(bar, textvariable=self._saved_count_var, style="Muted.TLabel").pack(side="left")
        ttk.Button(bar, text="Clear all", command=self._clear_saved).pack(side="right")
        ttk.Button(bar, text="Import JSON…", command=self._import_saved).pack(side="right", padx=(0, 6))
        ttk.Button(bar, text="Export JSON…", command=self._export_saved).pack(side="right", padx=(0, 6))
        self._notebook.add(saved_page, text="Saved ★")
        self._trials_scroll = ScrollFrame(self._notebook, bg=COLORS["bg"])
        self._notebook.add(self._trials_scroll, text="Trials ⚑")
        self._summary_scroll = ScrollFrame(self._notebook, bg=COLORS["bg"])
        self._notebook.add(self._summary_scroll, text="Summary")

        self._live_body = self._live_scroll.body
        self._schedule_body = self._schedule_scroll.body
        self._saved_body = self._saved_scroll.body
        self._trials_body = self._trials_scroll.body
        self._summary_body = self._summary_scroll.body
        self._tab_scrolls: dict[str, ScrollFrame] = {
            "live": self._live_scroll,
            "schedule": self._schedule_scroll,
            "saved": self._saved_scroll,
            "trials": self._trials_scroll,
            "summary": self._summary_scroll,
        }
        self._summary_scroll.canvas.bind(
            "<Configure>", self._on_summary_canvas_configure, add="+"
        )
        self._notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _install_mousewheel(self) -> None:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(sequence, self._handle_mousewheel, add="+")

    def _handle_mousewheel(self, event: tk.Event) -> str | None:
        widget = self.winfo_containing(event.x_root, event.y_root)
        while widget is not None:
            if isinstance(widget, tk.Canvas) and isinstance(widget.master, ScrollFrame):
                steps = 3
                if getattr(event, "num", None) == 4:
                    direction = -1
                elif getattr(event, "num", None) == 5:
                    direction = 1
                else:
                    delta = getattr(event, "delta", 0)
                    if delta == 0:
                        return None
                    direction = -1 if delta > 0 else 1
                    if abs(delta) >= 120:
                        steps = max(1, int(abs(delta) / 120)) * 3
                widget.master.scroll_by(direction * steps)
                return "break"
            widget = getattr(widget, "master", None)
        return None

    def _bind_keys(self) -> None:
        self.bind("<F5>", lambda _event: self.refresh(force=True))
        for sequence in ("<Control-f>", "<Control-F>"):
            self.bind(sequence, self._focus_search)

    def _focus_search(self, _event: tk.Event | None = None) -> str:
        self._search_entry.focus_set()
        self._search_entry.select_range(0, "end")
        return "break"

    # ------------------------------------------------------------- data flow

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _next_refresh_at(self, now: datetime) -> datetime:
        """Next UTC top-of-hour boundary, plus the post-boundary grace period."""
        return core.next_hour_boundary(now) + timedelta(
            seconds=self.HOUR_REFRESH_GRACE_SECONDS
        )

    def _startup(self) -> None:
        self._poll_fetch_queue()
        self._schedule_tick()
        self.refresh(force=False)
        self._start_update_check()

    def _start_update_check(self) -> None:
        """Ask GitHub Releases for a newer build in the background (Windows)."""
        if not updates.check_enabled():
            return
        worker = threading.Thread(target=self._update_worker, daemon=True)
        worker.start()
        self._update_poll_job = self.after(500, self._poll_update_queue)

    def _update_worker(self) -> None:
        self._update_queue.put(updates.fetch_latest_release())

    def _poll_update_queue(self) -> None:
        self._update_poll_job = None
        try:
            info = self._update_queue.get_nowait()
        except queue.Empty:
            self._update_poll_job = self.after(500, self._poll_update_queue)
            return
        self._maybe_show_update(info)

    def _maybe_show_update(self, info: updates.UpdateInfo | None) -> None:
        if info is None or not updates.is_newer(
            info.version, updates.current_version()
        ):
            return
        if self._skipped_update == info.version:
            return
        self._show_update_banner(info)

    def _show_update_banner(self, info: updates.UpdateInfo) -> None:
        self._dismiss_update_banner()
        header = self._header
        if header is None:
            return
        banner = ttk.Frame(header, style="UpdateBanner.TFrame", padding=(10, 4))
        banner.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        ttk.Label(
            banner,
            text=(
                f"Update available: v{info.version} "
                f"(you have v{updates.current_version()})"
            ),
            style="UpdateBanner.TLabel",
        ).pack(side="left")
        ttk.Button(banner, text="✕", width=3, command=self._dismiss_update).pack(
            side="right"
        )
        ttk.Button(
            banner,
            text="Download",
            command=lambda item=info: self._open_link(
                item.download_url or item.page_url
            ),
        ).pack(side="right", padx=(0, 6))
        self._update_banner = banner
        self._update_available = info

    def _dismiss_update(self) -> None:
        if self._update_available is not None:
            self._skipped_update = self._update_available.version
            self._state["skipped_update"] = self._skipped_update
            self._save_state()
        self._dismiss_update_banner()

    def _dismiss_update_banner(self) -> None:
        if self._update_banner is not None:
            self._update_banner.destroy()
            self._update_banner = None

    def refresh(self, *, force: bool = False) -> None:
        if self._loading:
            return
        self._loading = True
        self._refresh_at = self._next_refresh_at(self._now())
        self._update_status()
        worker = threading.Thread(target=self._fetch_worker, args=(force,), daemon=True)
        worker.start()

    def _fetch_worker(self, force: bool) -> None:
        payload: dict[str, Any] | None = None
        error: str | None = None
        trials_payload: dict[str, Any] | None = None
        trials_error: str | None = None
        try:
            payload = self._fetcher(force=force)
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI footer
            error = str(exc) or exc.__class__.__name__
        try:
            trials_payload = self._trials_fetcher(force=force)
        except Exception as exc:  # noqa: BLE001 - surfaced in the Trials tab
            trials_error = str(exc) or exc.__class__.__name__
        if trials_payload is not None:
            try:
                feed = core.normalize_trials(trials_payload)
                urls = [trial.image_url for trial in (*feed.active, *feed.upcoming)]
                for week in feed.weeks:
                    if week.state != "past":
                        urls.extend(trial.image_url for trial in week.trials)
                trial_images.download_missing(urls)
            except Exception:  # noqa: BLE001 - image cache is best effort
                pass
        self._fetch_queue.put((payload, error, trials_payload, trials_error))

    def _poll_fetch_queue(self) -> None:
        try:
            while True:
                item = self._fetch_queue.get_nowait()
                self._on_fetch_done(*item)
        except queue.Empty:
            pass
        self.after(150, self._poll_fetch_queue)

    def _on_fetch_done(
        self,
        payload: dict[str, Any] | None,
        error: str | None,
        trials_payload: dict[str, Any] | None = None,
        trials_error: str | None = None,
    ) -> None:
        self._loading = False
        changed = False
        if payload is not None:
            self._payload = payload
            self._last_updated = self._now()
            self._last_error = None
            self._rebuild_occurrences()
            self._refresh_at = self._next_refresh_at(self._now())
            changed = True
        else:
            self._last_error = error or "Unknown error"
            self._refresh_at = self._now() + timedelta(
                seconds=self.RETRY_REFRESH_SECONDS
            )
            if self._payload is None:
                changed = True
        if trials_payload is not None:
            try:
                self._trials_feed = core.normalize_trials(trials_payload)
                self._trials_error = None
                self._inherit_trial_rules()
            except ValueError as exc:
                self._trials_error = f"Unexpected trial data: {exc}"
            changed = True
        elif trials_error:
            self._trials_error = trials_error
            changed = True
        if changed:
            self._mark_dirty()
            self._render_active()
        self._update_status()
        self._update_footer()

    def _inherit_trial_rules(self) -> int:
        """Carry rules of earlier weeks over to returning trials and persist them."""
        if self._trials_feed is None or not self._trial_links:
            return 0
        links, carried = core.inherit_trial_rules(self._trial_links, self._trials_feed)
        if carried == 0:
            return 0
        self._trial_links = links
        self._state["trial_links"] = links
        self._save_state()
        return carried

    def _rebuild_occurrences(self) -> None:
        self._region_occurrences = {}
        if self._payload is None:
            self._occurrences = []
        else:
            try:
                self._region_occurrences = core.normalize_by_region(self._payload)
                self._occurrences = self._region_occurrences.get(self._region, [])
            except ValueError as exc:
                self._region_occurrences = {}
                self._occurrences = []
                self._last_error = f"Unexpected API data: {exc}"
        # Every region in the feed keyed by occurrence key, the selected region
        # first, so favorite/trial-event lookups resolve against it first.
        self._occurrence_index = {}
        for region in (self._region, *(r for r in core.REGIONS if r != self._region)):
            for occ in self._region_occurrences.get(region, []):
                self._occurrence_index.setdefault(occ.key, (region, occ))
        self._pair_kinds = {}
        for occ in self._occurrences:
            self._pair_kinds.setdefault(occ.pair_key, occ.kind)
        self._populate_filter_choices()
        self._status_snapshot = self._snapshot_statuses()

    # ---------------------------------------------------------------- filters

    def _populate_filter_choices(self) -> None:
        maps = core.available_maps(self._occurrences)
        conds = core.available_conditions(self._occurrences)
        if maps != self._map_names or not self._choices_built:
            self._map_names = maps
            self._map_vars = self._build_checks(self._maps_frame, maps, "maps")
        if conds != self._cond_names or not self._choices_built:
            self._cond_names = conds
            self._cond_vars = self._build_checks(self._conds_frame, conds, "conditions")
        self._choices_built = True
        self._sync_filter_widgets()

    def _build_checks(
        self, parent: ttk.Frame, names: list[str], which: str
    ) -> dict[str, tk.BooleanVar]:
        for child in parent.winfo_children():
            child.destroy()
        variables: dict[str, tk.BooleanVar] = {}
        rows = max((len(names) + 1) // 2, 1)
        for index, name in enumerate(names):
            row, column = index % rows, index // rows
            var = tk.BooleanVar(value=True)
            ttk.Checkbutton(
                parent, text=name, variable=var, style="Small.TCheckbutton",
                command=lambda: self._on_choice_toggled(which),
            ).grid(row=row, column=column, sticky="w", padx=(0, 6))
            variables[name] = var
        for column in (0, 1):
            parent.columnconfigure(column, weight=1, uniform="choices")
        return variables

    def _choice_names(self, which: str) -> list[str]:
        return self._map_names if which == "maps" else self._cond_names

    def _choice_vars(self, which: str) -> dict[str, tk.BooleanVar]:
        return self._map_vars if which == "maps" else self._cond_vars

    def _choice_all_var(self, which: str) -> tk.BooleanVar:
        return self._all_maps_var if which == "maps" else self._all_conds_var

    def _on_all_toggled(self, which: str) -> None:
        value = self._choice_all_var(which).get()
        for var in self._choice_vars(which).values():
            var.set(value)
        self._on_choice_toggled(which)

    def _on_choice_toggled(self, which: str) -> None:
        names = self._choice_names(which)
        variables = self._choice_vars(which)
        selected = tuple(name for name in names if variables[name].get())
        all_selected = bool(names) and len(selected) == len(names)
        self._choice_all_var(which).set(all_selected)
        self._set_filters(**{which: None if all_selected else selected})

    def _sync_filter_widgets(self) -> None:
        self._window_var.set(self._filters.window)
        self._kind_var.set(self._filters.kind)
        if self._search_var.get() != self._filters.search:
            self._search_var.set(self._filters.search)
        self._starred_only_var.set(self._filters.only_starred)
        self._has_note_var.set(self._filters.has_note)
        pairs = (("maps", self._filters.maps), ("conditions", self._filters.conditions))
        for which, selection in pairs:
            names = self._choice_names(which)
            variables = self._choice_vars(which)
            for name in names:
                variables[name].set(selection is None or name in selection)
            all_selected = selection is None or (
                bool(names) and all(name in selection for name in names)
            )
            self._choice_all_var(which).set(all_selected)

    def _on_filter_widget_changed(self, *_args: Any) -> None:
        self._set_filters(
            window=self._window_var.get(),
            kind=self._kind_var.get(),
            only_starred=self._starred_only_var.get(),
            has_note=self._has_note_var.get(),
        )

    def _on_search_typed(self, *_args: Any) -> None:
        if self._search_job is not None:
            try:
                self.after_cancel(self._search_job)
            except ValueError:
                pass
        self._search_job = self.after(200, self._apply_search)

    def _apply_search(self) -> None:
        self._search_job = None
        query = self._search_var.get().strip()
        if query != self._filters.search:
            self._set_filters(search=query)

    def _clear_search(self) -> None:
        self._search_var.set("")
        self._apply_search()

    def _reset_filters(self) -> None:
        self._filters = core.Filters()
        self._state["filters"] = self._filters.to_dict()
        self._save_state()
        self._sync_filter_widgets()
        self._mark_dirty()
        self._render_active()

    def _set_filters(self, **changes: Any) -> None:
        updated = dataclasses.replace(self._filters, **changes)
        if updated == self._filters:
            return
        self._filters = updated
        self._state["filters"] = updated.to_dict()
        self._save_state()
        self._mark_dirty()
        self._render_active()

    def _save_state(self) -> None:
        try:
            store.save_state(self._state)
            self._save_error = None
        except OSError as exc:
            self._save_error = f"Could not save state: {exc}"
        self._update_footer()

    def _on_region_selected(self, _event: Any = None) -> None:
        lookup = {label: key for key, label in core.REGION_LABELS.items()}
        region = lookup.get(self._region_var.get())
        if region is None or region == self._region:
            return
        self._region = region
        self._state["region"] = region
        self._save_state()
        self._rebuild_occurrences()
        self._mark_dirty()
        self._render_active()
        self._update_footer()

    # ------------------------------------------------------------ view state

    def _current_tab_name(self) -> str:
        try:
            index = self._notebook.index(self._notebook.select())
        except tk.TclError:
            return self._current_tab
        if 0 <= index < len(TAB_NAMES):
            return TAB_NAMES[index]
        return self._current_tab

    def _on_tab_changed(self, _event: Any = None) -> None:
        self._current_tab = self._current_tab_name()
        self._render_active()

    def _mark_dirty(self, *names: str) -> None:
        for name in (names or TAB_NAMES):
            self._dirty[name] = True

    def _render_active(self) -> None:
        self._render_tab(self._current_tab)

    def _render_tab(self, name: str) -> None:
        scroll = self._tab_scrolls.get(name)
        offset = scroll.scroll_offset() if scroll is not None else 0.0
        if name == "live":
            self._render_live()
        elif name == "schedule":
            self._render_schedule()
        elif name == "saved":
            self._render_saved()
        elif name == "trials":
            self._render_trials()
        else:
            self._render_summary()
        self._dirty[name] = False
        if scroll is not None and offset > 0:
            scroll.restore_offset(offset)

    @staticmethod
    def _clear_children(widget: tk.Misc) -> None:
        for child in widget.winfo_children():
            child.destroy()

    # ------------------------------------------------------------------ ticker

    def _schedule_tick(self) -> None:
        self.after(1000, self._tick)

    def _tick(self) -> None:
        now = self._now()
        if now >= self._refresh_at and not self._loading:
            self.refresh(force=True)
        for name in TAB_NAMES:
            for update in list(self._tick_updaters[name]):
                try:
                    update()
                except tk.TclError:
                    pass
        if self._snapshot_statuses(now) != self._status_snapshot:
            self._status_snapshot = self._snapshot_statuses(now)
            self._mark_dirty()
            self._render_active()
        self._update_status()
        self._update_footer()
        self._schedule_tick()

    def _snapshot_statuses(self, now: datetime | None = None) -> dict[str, str]:
        moment = now or self._now()
        # Every region in the feed, so a transition in a linked event from any
        # region refreshes the tabs that show it (Trials, Saved, …).
        return {
            key: occ.status(moment)
            for key, (_region, occ) in self._occurrence_index.items()
        }

    def _update_status(self) -> None:
        if self._loading:
            self._status_var.set("Loading map conditions…")
            return
        if self._last_updated is None:
            self._status_var.set(
                "Could not load conditions" if self._last_error else "Waiting for data…"
            )
            return
        updated = core.to_local(self._last_updated).strftime("%H:%M:%S")
        entries = len(self._payload.get("conditions", [])) if isinstance(self._payload, dict) else 0
        next_refresh = core.to_local(self._refresh_at).strftime("%H:%M")
        parts = [
            f"Updated {updated}",
            f"{entries} entries in feed",
            f"auto-refresh {next_refresh}",
        ]
        if self._last_error:
            parts.append("retrying — showing last good data")
        self._status_var.set(" · ".join(parts))

    def _update_footer(self) -> None:
        region_label = core.REGION_LABELS.get(self._region, self._region)
        if self._occurrences:
            horizon = core.data_horizon(self._occurrences)
            now = self._now()
            if horizon is not None and horizon > now:
                local = core.to_local(horizon)
                self._horizon_var.set(
                    f"{region_label}: {len(self._occurrences)} occurrences · schedule ends "
                    f"{core.format_day_label(local.date())} {local:%H:%M} local "
                    f"(+{core.format_countdown(horizon - now)} from now)"
                )
            else:
                self._horizon_var.set(
                    "The API window has ended — press ⟳ Refresh to fetch the next one."
                )
        elif self._payload is not None:
            self._horizon_var.set(f"No occurrences for {region_label} in the current API window.")
        else:
            self._horizon_var.set("")
        problems = [
            text
            for text in (self._last_error, self._trials_error, self._save_error)
            if text
        ]
        self._error_var.set("⚠ " + " · ".join(problems) if problems else "")

    # ------------------------------------------------------- stars and notes

    def _lookup_occurrence(
        self, key: str
    ) -> tuple[str | None, core.Occurrence | None]:
        """Region and occurrence for ``key`` from any region in the current feed."""
        found = self._occurrence_index.get(key)
        if found is None:
            return None, None
        return found

    def _all_occurrences(self) -> list[core.Occurrence]:
        """Occurrences of every region in the current feed."""
        return [
            occ
            for region in core.REGIONS
            for occ in self._region_occurrences.get(region, [])
        ]

    def _resolve_favorite(
        self, key: str
    ) -> tuple[str | None, core.Occurrence | None]:
        """Region and occurrence (if in the feed) of a saved slot.

        The region recorded when the slot was starred wins; legacy favorites
        without one are resolved from the current feed across all regions.
        """
        stored = self._favorite_regions.get(key)
        if stored is not None:
            occurrences = self._region_occurrences.get(stored, [])
            return stored, core.find_occurrence(occurrences, key)
        return self._lookup_occurrence(key)

    def _kind_for_key(self, key: str, region: str | None = None) -> str:
        try:
            map_name, condition, _ = core.split_occurrence_key(key)
        except ValueError:
            map_name, condition = core.split_pair_key(key)
        if region is None or region == self._region:
            kind = self._pair_kinds.get(core.pair_key(map_name, condition))
            if kind:
                return kind
            occurrences = self._occurrences
        else:
            occurrences = self._region_occurrences.get(region, [])
        for occ in occurrences:
            if occ.map_name == map_name and occ.condition_name == condition:
                return occ.kind
        return "minor"

    def _star_button(self, parent: tk.Misc, key: str) -> ttk.Button:
        saved = key in self._favorites
        button = ttk.Button(
            parent,
            text="★ Saved" if saved else "☆ Save",
            style="CardStarOn.TButton" if saved else "CardStar.TButton",
            command=lambda: self.toggle_favorite(key),
            takefocus=False,
        )
        bucket = self._star_buttons.setdefault(key, [])
        bucket[:] = [existing for existing in bucket if _widget_alive(existing)]
        bucket.append(button)
        return button

    def _note_button(self, parent: tk.Misc, key: str) -> ttk.Button:
        has_note = bool(self._notes.get(key, "").strip())
        return ttk.Button(
            parent,
            text="Edit note…" if has_note else "Note…",
            style="Card.TButton",
            command=lambda: self.open_note_dialog(key),
            takefocus=False,
        )

    def toggle_favorite(self, key: str) -> None:
        if key in self._favorites:
            self._favorites.discard(key)
            self._favorite_regions.pop(key, None)
        else:
            self._favorites.add(key)
            self._favorite_regions[key] = self._region
        self._state["favorites"] = sorted(self._favorites)
        self._state["favorite_regions"] = dict(self._favorite_regions)
        self._save_state()
        self._refresh_star_buttons()
        self._dirty["saved"] = True
        self._update_saved_count()
        if self._filters.only_starred:
            self._mark_dirty("live", "schedule")
            self._render_active()
        elif self._current_tab == "saved":
            self._render_active()

    def _refresh_star_buttons(self) -> None:
        stale: list[str] = []
        for key, buttons in self._star_buttons.items():
            alive = [button for button in buttons if _widget_alive(button)]
            if not alive:
                stale.append(key)
                continue
            saved = key in self._favorites
            text = "★ Saved" if saved else "☆ Save"
            style = "CardStarOn.TButton" if saved else "CardStar.TButton"
            for button in alive:
                try:
                    button.configure(text=text, style=style)
                except tk.TclError:
                    pass
            self._star_buttons[key] = alive
        for key in stale:
            del self._star_buttons[key]

    def open_note_dialog(self, key: str) -> None:
        occurrence = core.find_occurrence(self._occurrences, key)
        region: str | None = None
        if occurrence is None:
            region, occurrence = self._resolve_favorite(key)
        try:
            map_name, condition, start = core.split_occurrence_key(key)
        except ValueError:
            map_name, condition = core.split_pair_key(key)
            start = None
        kind = (
            occurrence.kind
            if occurrence is not None
            else self._kind_for_key(key, region)
        )
        heading = f"{map_name} · {condition}"
        if occurrence is not None:
            local_start = core.to_local(occurrence.start)
            heading += (
                f" · {core.format_day_label(local_start.date())} "
                f"{core.format_time_range(occurrence.start, occurrence.end)}"
            )
        elif start is not None:
            local_start = core.to_local(start)
            heading += f" · {core.format_day_label(local_start.date())} {local_start:%H:%M}"
        NoteDialog(
            self,
            heading=heading,
            badge_text=kind.upper(),
            badge_style_name=badge_style(kind),
            initial=self._notes.get(key, ""),
            on_save=lambda text: self._save_note(key, text),
            on_delete=lambda: self._save_note(key, ""),
        )

    def _save_note(self, key: str, text: str) -> None:
        cleaned = text.strip()
        if cleaned:
            self._notes[key] = cleaned
        else:
            self._notes.pop(key, None)
        self._state["notes"] = dict(self._notes)
        self._save_state()
        self._mark_dirty()
        self._render_active()
        self._update_saved_count()

    def _update_saved_count(self) -> None:
        count = len(self._favorites)
        with_notes = sum(1 for key in self._favorites if self._notes.get(key, "").strip())
        if count:
            suffix = "" if count == 1 else "s"
            self._saved_count_var.set(
                f"{count} saved slot{suffix} · {with_notes} with notes"
            )
        else:
            self._saved_count_var.set("Nothing saved yet")

    # --------------------------------------------------------- saved actions

    def _export_saved(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export saved conditions",
            defaultextension=".json",
            initialfile="arcraiders-saved-conditions.json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            store.export_state(self._state, path)
        except OSError as exc:
            messagebox.showerror("Export failed", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Export complete", f"Saved favorites and notes to:\n{path}", parent=self
        )

    def _import_saved(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Import saved conditions",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            imported = store.import_state(path)
        except store.StateError as exc:
            messagebox.showerror("Import failed", str(exc), parent=self)
            return
        self._favorites = set(imported["favorites"])
        self._favorite_regions = dict(imported.get("favorite_regions") or {})
        self._notes = dict(imported["notes"])
        self._filters = core.Filters.from_dict(imported["filters"])
        self._trial_links = {key: dict(value) for key, value in imported["trial_links"].items()}
        self._trial_points = dict(imported["trial_points"])
        self._state["favorites"] = list(imported["favorites"])
        self._state["favorite_regions"] = dict(self._favorite_regions)
        self._state["notes"] = dict(imported["notes"])
        self._state["trial_links"] = self._trial_links
        self._state["trial_points"] = self._trial_points
        self._state["filters"] = dict(imported["filters"])
        self._inherit_trial_rules()
        if imported["region"]:
            self._region = imported["region"]
            self._state["region"] = self._region
            self._region_var.set(core.REGION_LABELS[self._region])
            self._rebuild_occurrences()
        self._save_state()
        self._sync_filter_widgets()
        self._refresh_star_buttons()
        self._mark_dirty()
        self._render_active()
        self._update_saved_count()
        messagebox.showinfo(
            "Import complete",
            f"Imported {len(self._favorites)} saved condition(s) and "
            f"{len(self._notes)} note(s).",
            parent=self,
        )

    def _clear_saved(self) -> None:
        if not self._favorites and not self._notes:
            return
        confirmed = messagebox.askyesno(
            "Clear saved data",
            "Remove all saved conditions and notes? This cannot be undone.",
            parent=self,
        )
        if not confirmed:
            return
        self._favorites.clear()
        self._favorite_regions.clear()
        self._notes.clear()
        self._state["favorites"] = []
        self._state["favorite_regions"] = {}
        self._state["notes"] = {}
        self._save_state()
        self._refresh_star_buttons()
        self._mark_dirty()
        self._render_active()
        self._update_saved_count()

    # --------------------------------------------------------------- trials

    def _fallback_trial_weeks(self, feed: core.TrialFeed) -> list[core.TrialWeek]:
        weeks: list[core.TrialWeek] = []
        if feed.active:
            weeks.append(
                core.TrialWeek(None, None, None, feed.active_window_end, "active", feed.active)
            )
        if feed.upcoming:
            weeks.append(
                core.TrialWeek(None, None, feed.next_window_start, None, "upcoming", feed.upcoming)
            )
        return weeks

    def _visible_trial_weeks(self, feed: core.TrialFeed) -> list[core.TrialWeek]:
        weeks = [week for week in feed.weeks if week.state != "past"]
        return weeks or self._fallback_trial_weeks(feed)

    def _week_label(self, week: core.TrialWeek, now: datetime) -> str:
        if week.season is not None and week.week is not None:
            title = f"S{week.season} · W{week.week:02d}"
        else:
            title = "This week" if week.state == "active" else "Next week"
        if week.state == "active":
            return f"{title} — this week"
        if week.start is not None:
            local = core.to_local(week.start)
            return f"{title} — starts {core.format_day_label(local.date())} {local:%H:%M}"
        return title

    def _selected_trial_week(
        self, feed: core.TrialFeed, now: datetime
    ) -> core.TrialWeek | None:
        weeks = self._visible_trial_weeks(feed)
        self._trial_weeks = weeks
        if not weeks:
            return None
        for week in weeks:
            if week.key == self._trial_week_key:
                return week
        chosen = next((week for week in weeks if week.state == "active"), weeks[0])
        self._trial_week_key = chosen.key
        return chosen

    def _on_trial_week_selected(self, _event: Any = None) -> None:
        label = self._trial_week_var.get()
        now = self._now()
        for week in self._trial_weeks:
            if self._week_label(week, now) == label:
                self._trial_week_key = week.key
                break
        self._render_trials()

    def _trial_meta_text(self, trial: core.Trial) -> str:
        parts: list[str] = []
        if trial.type:
            parts.append(trial.type)
        if trial.multiplier is not None:
            parts.append(f"×{trial.multiplier:g}")
        if trial.milestones:
            parts.append("goals " + " / ".join(f"{value:,}" for value in trial.milestones))
        if trial.map_names:
            parts.append("map: " + ", ".join(trial.map_names))
        return " · ".join(parts) if parts else "Weekly trial"

    def _trial_progress_text(self, progress: core.TrialProgress) -> str:
        points = f"{progress.points:,}"
        if not progress.milestones:
            return f"{points} pts"
        if progress.complete:
            goals = " / ".join(f"{value:,}" for value in progress.milestones)
            return f"{points} pts · all goals reached ✓ ({goals})"
        parts: list[str] = [f"{points} pts"]
        for value in progress.milestones:
            if value in progress.reached:
                parts.append(f"{value:,} ✓")
            elif value == progress.next_milestone:
                parts.append(f"next goal {value:,} ({progress.remaining:,} to go)")
            else:
                parts.append(f"{value:,}")
        return " · ".join(parts)

    def open_points_dialog(self, trial: core.Trial) -> None:
        details: list[str] = []
        if trial.multiplier is not None:
            details.append(f"×{trial.multiplier:g} multiplier")
        if trial.milestones:
            details.append(
                "goals " + " / ".join(f"{value:,}" for value in trial.milestones)
            )
        subheading = (
            " · ".join(details)
            if details
            else "No milestone goals listed for this trial"
        )
        current = int(self._trial_points.get(trial.id, 0))
        PointsDialog(
            self,
            heading=f"Points — {trial.name}",
            subheading=subheading,
            initial=current,
            on_save=lambda value: self.set_trial_points(trial.id, value),
            on_clear=lambda: self.set_trial_points(trial.id, 0),
        )

    def set_trial_points(self, trial_id: str, points: int | None) -> None:
        try:
            value = max(0, int(points)) if points is not None else 0
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            self._trial_points[trial_id] = value
        else:
            self._trial_points.pop(trial_id, None)
        self._state["trial_points"] = dict(self._trial_points)
        self._save_state()
        self._mark_dirty()
        self._render_active()

    def _event_slot_text(
        self,
        occurrence_key: str,
        occurrence: core.Occurrence | None,
        now: datetime,
        region: str | None = None,
    ) -> str:
        try:
            map_name, condition, start = core.split_occurrence_key(occurrence_key)
        except ValueError:
            return occurrence_key
        if occurrence is None:
            local = core.to_local(start)
            return (
                f"{core.format_day_label(local.date())} {local:%H:%M} local"
                f" · {map_name} · {condition} · not in the current API window"
            )
        local_start = core.to_local(occurrence.start)
        text = (
            f"{core.format_day_label(local_start.date())} "
            f"{core.format_time_range(occurrence.start, occurrence.end)}"
            f" · {map_name} · {condition} · {core.countdown_text(occurrence, now)}"
        )
        if region is not None:
            return f"{text} · {core.REGION_LABELS.get(region, region)}"
        return text

    def _trial_info(self, trial_id: str) -> tuple[str, str]:
        if self._trials_feed is not None:
            trial = self._trials_feed.by_id.get(trial_id)
            if trial is not None:
                return trial.name, trial.image_url
        snapshot = self._trial_links.get(trial_id) or {}
        name = str(snapshot.get("name") or trial_id)
        return name, str(snapshot.get("image_url") or "")

    def _trial_button(self, parent: tk.Misc, occurrence_key: str) -> ttk.Button:
        linked = bool(core.occurrence_trial_ids(self._trial_links, occurrence_key))
        return ttk.Button(
            parent,
            text="⚑ Trials…" if linked else "⚑ Trial…",
            style="CardStarOn.TButton" if linked else "Card.TButton",
            command=lambda key=occurrence_key: self.open_trial_link_dialog(key),
            takefocus=False,
        )

    def _trial_chips(self, parent: tk.Misc, occurrence_key: str) -> ttk.Frame | None:
        trial_ids = core.occurrence_trial_ids(self._trial_links, occurrence_key)
        if not trial_ids:
            return None
        frame = ttk.Frame(parent, style="Card.TFrame")
        for trial_id in trial_ids:
            name, image_url = self._trial_info(trial_id)
            photo = self._photo_cache.get(image_url, (20, 20))
            if photo is not None:
                ttk.Label(frame, image=photo, style="Card.TLabel").pack(
                    side="left", padx=(0, 4)
                )
            ttk.Label(frame, text=f"⚑ {name}", style="CardNote.TLabel").pack(
                side="left", padx=(0, 12)
            )
        return frame

    def _open_link(self, url: str) -> None:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - opening a browser is best effort
            pass

    def _save_trial_links(self, links: dict[str, dict[str, Any]]) -> None:
        self._trial_links = links
        self._state["trial_links"] = links
        self._save_state()
        self._mark_dirty()
        self._render_active()

    def _apply_trial_events(self, trial: core.Trial, selected: set[str]) -> None:
        links = self._trial_links
        attached = set(core.trial_events(links, trial.id))
        for occurrence_key in attached - selected:
            links = core.unlink_trial_event(links, trial.id, occurrence_key)
        for occurrence_key in selected:
            links = core.link_trial_event(links, trial, occurrence_key)
        self._save_trial_links(links)

    def detach_trial_event(self, trial_id: str, occurrence_key: str) -> None:
        self._save_trial_links(
            core.unlink_trial_event(self._trial_links, trial_id, occurrence_key)
        )

    def clear_ended_trial_events(self, *, confirm: bool = True) -> int:
        """Remove events that have ended (or left the feed) from all trials."""
        pruned, removed = core.prune_ended_trial_events(
            self._trial_links, self._all_occurrences(), self._now()
        )
        if removed == 0:
            return 0
        if confirm:
            plural = "" if removed == 1 else "s"
            confirmed = messagebox.askyesno(
                "Clear ended events",
                f"Remove {removed} ended event{plural} from your trial plan?",
                parent=self,
            )
            if not confirmed:
                return 0
        self._save_trial_links(pruned)
        return removed

    def clear_trial_events(self, trial_id: str, *, confirm: bool = True) -> int:
        """Remove every planned event attached to one trial (live, upcoming, past)."""
        events = core.trial_events(self._trial_links, trial_id)
        if not events:
            return 0
        if confirm:
            snapshot = self._trial_links.get(trial_id) or {}
            name = str(snapshot.get("name") or trial_id)
            plural = "" if len(events) == 1 else "s"
            confirmed = messagebox.askyesno(
                "Clear all events",
                f"Remove all {len(events)} planned event{plural} from “{name}”?",
                parent=self,
            )
            if not confirmed:
                return 0
        links = self._trial_links
        for occurrence_key in events:
            links = core.unlink_trial_event(links, trial_id, occurrence_key)
        self._save_trial_links(links)
        return len(events)

    def add_trial_rule(self, trial: core.Trial, rule: Mapping[str, Any]) -> None:
        """Assign one map / condition rule to ``trial`` and save."""
        self._save_trial_links(core.add_trial_rule(self._trial_links, trial, rule))

    def remove_trial_rule(self, trial_id: str, rule: Mapping[str, Any]) -> None:
        """Remove one condition rule from ``trial_id`` and save."""
        self._save_trial_links(core.remove_trial_rule(self._trial_links, trial_id, rule))

    def clear_trial_rules(self, trial_id: str, *, confirm: bool = True) -> int:
        """Remove every condition rule of one trial (events are kept)."""
        rules = core.trial_rules(self._trial_links, trial_id)
        if not rules:
            return 0
        if confirm:
            snapshot = self._trial_links.get(trial_id) or {}
            name = str(snapshot.get("name") or trial_id)
            plural = "" if len(rules) == 1 else "s"
            confirmed = messagebox.askyesno(
                "Clear condition rules",
                f"Remove all {len(rules)} condition rule{plural} from “{name}”?",
                parent=self,
            )
            if not confirmed:
                return 0
        links = self._trial_links
        for rule in rules:
            links = core.remove_trial_rule(links, trial_id, rule)
        self._save_trial_links(links)
        return len(rules)

    def open_trial_rule_dialog(self, trial: core.Trial) -> None:
        occurrences = self._all_occurrences()
        maps = core.available_maps(occurrences)
        conditions = core.available_conditions(occurrences)
        initial_map = trial.map_names[0] if trial.map_names else ""
        TrialRuleDialog(
            self,
            heading=f"Condition rules — {trial.name}",
            subheading=(
                "Assign a map, a condition or both. Every matching slot on the "
                "schedule shows this trial automatically and keeps working after "
                "events expire."
            ),
            maps=maps,
            conditions=conditions,
            rules=core.trial_rules(self._trial_links, trial.id),
            initial_map=initial_map,
            on_add=lambda rule: self.add_trial_rule(trial, rule),
            on_remove=lambda rule: self.remove_trial_rule(trial.id, rule),
            on_clear=lambda: self.clear_trial_rules(trial.id, confirm=False),
        )

    def _apply_occurrence_trials(
        self,
        occurrence_key: str,
        selected: Mapping[str, Mapping[str, str]],
        *,
        links: Mapping[str, dict[str, Any]] | None = None,
    ) -> None:
        payload = {trial_id: dict(meta) for trial_id, meta in selected.items()}
        base = self._trial_links if links is None else links
        self._save_trial_links(core.set_occurrence_trials(base, occurrence_key, payload))

    def open_trial_event_picker(self, trial: core.Trial) -> None:
        now = self._now()
        attached = set(core.trial_events(self._trial_links, trial.id))
        rows: list[tuple[str | None, str, bool | None]] = []
        row_groups: dict[str, str] = {}
        known_keys = set(self._occurrence_index)
        missing = [key for key in attached if key not in known_keys]
        if missing:
            rows.append((None, "ATTACHED — OUTSIDE THE CURRENT API WINDOW", None))
            for key in core.sort_occurrence_keys(missing):
                rows.append((key, self._event_slot_text(key, None, now), True))
        for region in core.REGIONS:
            for occurrence in self._region_occurrences.get(region, []):
                if occurrence.end <= now or occurrence.key in row_groups:
                    continue
                row_groups[occurrence.key] = region
                rows.append(
                    (
                        occurrence.key,
                        self._event_slot_text(occurrence.key, occurrence, now),
                        occurrence.key in attached,
                    )
                )
        groups = [
            (region, core.REGION_LABELS[region], region == self._region)
            for region in core.REGIONS
        ]

        def on_apply(selected: set[str]) -> None:
            self._apply_trial_events(trial, selected)

        CheckPickerDialog(
            self,
            heading=f"Add events — {trial.name}",
            subheading=(
                "Tick the regions to show, then the map · condition · day/time "
                "slots planned for this trial. Slots matched by a condition rule "
                "already show on the schedule and need no event here."
            ),
            rows=rows,
            groups=groups,
            row_groups=row_groups,
            on_apply=on_apply,
            apply_text="Attach selected",
            searchable=True,
            select_all=True,
            empty_text="No upcoming conditions in the API window.",
        )

    def open_trial_link_dialog(self, occurrence_key: str) -> None:
        now = self._now()
        linked_ids = core.occurrence_trial_ids(self._trial_links, occurrence_key)
        explicit_ids = set(
            core.occurrence_explicit_trial_ids(self._trial_links, occurrence_key)
        )
        rule_ids = set(core.occurrence_rule_trial_ids(self._trial_links, occurrence_key))
        meta: dict[str, dict[str, str]] = {}
        rows: list[tuple[str | None, str, bool | None]] = []
        feed = self._trials_feed
        if feed is not None:
            for week in self._visible_trial_weeks(feed):
                rows.append((None, self._week_label(week, now).upper(), None))
                for trial in week.trials:
                    if trial.id in meta:
                        continue
                    meta[trial.id] = {
                        "trial_id": trial.trial_id,
                        "name": trial.name,
                        "image_url": trial.image_url,
                    }
                    label = trial.name
                    if trial.id in rule_ids and trial.id not in explicit_ids:
                        label = f"{trial.name} · via condition rule"
                    rows.append((trial.id, label, trial.id in linked_ids))
        extras = [trial_id for trial_id in linked_ids if trial_id not in meta]
        if extras:
            rows.append((None, "ALSO LINKED — NOT IN THE CURRENT TRIAL FEED", None))
            for trial_id in extras:
                name, image = self._trial_info(trial_id)
                snapshot = self._trial_links.get(trial_id) or {}
                meta[trial_id] = {
                    "trial_id": str(snapshot.get("trial_id") or ""),
                    "name": name,
                    "image_url": image,
                }
                label = name
                if trial_id in rule_ids and trial_id not in explicit_ids:
                    label = f"{name} · via condition rule"
                rows.append((trial_id, label, True))

        def on_apply(selected: set[str]) -> None:
            links = self._trial_links
            # Unticking a trial that is only matched by a rule removes the
            # matching rule; explicit links are handled by set_occurrence_trials.
            for trial_id in rule_ids - selected:
                links = core.unlink_trial_rule_matches(links, trial_id, occurrence_key)
            payload = {
                trial_id: meta.get(
                    trial_id, {"trial_id": "", "name": trial_id, "image_url": ""}
                )
                for trial_id in selected
                if not (trial_id in rule_ids and trial_id not in explicit_ids)
            }
            self._apply_occurrence_trials(occurrence_key, payload, links=links)

        sub_region, sub_occurrence = self._lookup_occurrence(occurrence_key)
        CheckPickerDialog(
            self,
            heading="Trials for this event",
            subheading=self._event_slot_text(
                occurrence_key, sub_occurrence, now, sub_region
            ),
            rows=rows,
            on_apply=on_apply,
            apply_text="Apply",
            empty_text="No weekly trials loaded yet — press ⟳ Refresh to fetch them.",
        )

    def _render_trials(self) -> None:
        body = self._trials_body
        self._clear_children(body)
        self._tick_updaters["trials"] = []
        now = self._now()
        header = ttk.Frame(body, padding=(10, 8, 10, 2))
        header.pack(fill="x")
        ttk.Label(header, text="WEEKLY TRIALS", style="Heading.TLabel").pack(side="left")
        ttk.Button(
            header, text="⟳ Refresh", command=lambda: self.refresh(force=True)
        ).pack(side="right")
        ttk.Label(
            body,
            text="Trial data & images: MetaForge — metaforge.app/arc-raiders",
            style="Muted.TLabel",
        ).pack(anchor="w", padx=10)
        if self._trials_feed is None:
            if self._trials_error:
                self._empty_message(
                    body,
                    "Could not load weekly trials:\n"
                    + self._trials_error
                    + "\n\nPress ⟳ Refresh (or F5) to try again.",
                )
            else:
                self._empty_message(body, "Loading weekly trials…")
            return
        feed = self._trials_feed
        window_parts: list[str] = []
        if feed.active_window_end is not None:
            if feed.active_window_end > now:
                local_end = core.to_local(feed.active_window_end)
                window_parts.append(
                    f"current window ends {core.format_day_label(local_end.date())} "
                    f"{local_end:%H:%M} local (in {core.format_countdown(feed.active_window_end - now)})"
                )
            else:
                window_parts.append("current window has ended")
        if feed.next_window_start is not None and feed.next_window_start > now:
            local_next = core.to_local(feed.next_window_start)
            window_parts.append(
                f"next window starts {core.format_day_label(local_next.date())} "
                f"{local_next:%H:%M} local (in {core.format_countdown(feed.next_window_start - now)})"
            )
        if window_parts:
            ttk.Label(body, text=" · ".join(window_parts), style="Muted.TLabel").pack(
                anchor="w", padx=10, pady=(2, 0)
            )
        if self._trials_error:
            ttk.Label(
                body,
                text="⚠ " + self._trials_error + " — showing the last good data",
                style="Error.TLabel",
            ).pack(anchor="w", padx=10, pady=(2, 0))
        week = self._selected_trial_week(feed, now)
        if week is None:
            self._empty_message(body, "No weekly trials in the feed right now.")
            return
        selector_row = ttk.Frame(body, padding=(10, 8, 10, 2))
        selector_row.pack(fill="x")
        ttk.Label(selector_row, text="Week", style="Muted.TLabel").pack(
            side="left", padx=(0, 6)
        )
        labels = [self._week_label(item, now) for item in self._trial_weeks]
        current_label = self._week_label(week, now)
        if self._trial_week_var.get() != current_label:
            self._trial_week_var.set(current_label)
        week_box = ttk.Combobox(
            selector_row,
            textvariable=self._trial_week_var,
            values=labels,
            state="readonly",
            width=42,
        )
        week_box.pack(side="left")
        week_box.bind("<<ComboboxSelected>>", self._on_trial_week_selected)
        ttk.Label(
            selector_row, text=f"{len(week.trials)} trials", style="Muted.TLabel"
        ).pack(side="left", padx=(10, 0))
        _, ended_count = core.prune_ended_trial_events(
            self._trial_links, self._all_occurrences(), now
        )
        if ended_count:
            ttk.Button(
                selector_row,
                text=f"Clear ended events ({ended_count})",
                command=self.clear_ended_trial_events,
            ).pack(side="right")
        for trial in week.trials:
            self._build_trial_card(body, trial, now)
        archived = [trial_id for trial_id in self._trial_links if trial_id not in feed.by_id]
        if archived:
            ttk.Label(
                body, text="PLANNED FROM EARLIER WEEKS", style="Heading.TLabel"
            ).pack(anchor="w", padx=10, pady=(14, 2))
            for trial_id in sorted(archived):
                snapshot = self._trial_links.get(trial_id) or {}
                synthetic = core.Trial(
                    id=trial_id,
                    trial_id=str(snapshot.get("trial_id") or trial_id),
                    name=str(snapshot.get("name") or trial_id),
                    image_url=str(snapshot.get("image_url") or ""),
                    state="catalog",
                )
                self._build_trial_card(body, synthetic, now)

    def _build_trial_card(self, parent: tk.Misc, trial: core.Trial, now: datetime) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=(12, 10))
        card.pack(fill="x", padx=10, pady=4)
        card.columnconfigure(1, weight=1)

        photo = self._photo_cache.get(trial.image_url, (132, 74))
        if photo is not None:
            ttk.Label(card, image=photo, style="Card.TLabel").grid(
                row=0, column=0, rowspan=2, sticky="nw", padx=(0, 10)
            )
        else:
            ttk.Label(card, text="⚑", style="CardTitle.TLabel").grid(
                row=0, column=0, rowspan=2, sticky="nw", padx=(0, 10)
            )

        ttk.Label(
            card,
            text=trial.name,
            style="CardTitle.TLabel",
            justify="left",
            wraplength=520,
        ).grid(row=0, column=1, sticky="w")
        ttk.Label(
            card,
            text=self._trial_meta_text(trial),
            style="CardMuted.TLabel",
            justify="left",
        ).grid(row=1, column=1, sticky="w", pady=(2, 0))

        points = int(self._trial_points.get(trial.id, 0))
        progress = core.trial_progress(points, trial.milestones)
        events_row = 2
        if progress.milestones or progress.points:
            points_frame = ttk.Frame(card, style="Card.TFrame")
            points_frame.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
            if progress.target is not None:
                ttk.Progressbar(
                    points_frame,
                    style="Live.Horizontal.TProgressbar",
                    maximum=progress.target,
                    value=min(progress.points, progress.target),
                    length=180,
                ).pack(side="left", padx=(0, 10))
            ttk.Label(
                points_frame,
                text=self._trial_progress_text(progress),
                style="CardMuted.TLabel",
            ).pack(side="left")
            events_row = 3

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=0, column=2, rowspan=2, sticky="ne")
        ttk.Button(
            actions,
            text="Add event…",
            style="Card.TButton",
            command=lambda item=trial: self.open_trial_event_picker(item),
            takefocus=False,
        ).pack(side="left")
        ttk.Button(
            actions,
            text="Map/condition…",
            style="Card.TButton",
            command=lambda item=trial: self.open_trial_rule_dialog(item),
            takefocus=False,
        ).pack(side="left", padx=(6, 0))
        ttk.Button(
            actions,
            text=f"Points: {progress.points:,}" if progress.points else "Set points…",
            style="Card.TButton",
            command=lambda item=trial: self.open_points_dialog(item),
            takefocus=False,
        ).pack(side="left", padx=(6, 0))
        if trial.guide_link:
            ttk.Button(
                actions,
                text="Guide ↗",
                style="Card.TButton",
                command=lambda url=trial.guide_link: self._open_link(url),
                takefocus=False,
            ).pack(side="left", padx=(6, 0))

        events_frame = ttk.Frame(card, style="Card.TFrame")
        events_frame.grid(
            row=events_row, column=0, columnspan=3, sticky="ew", pady=(8, 0)
        )
        events = core.trial_events(self._trial_links, trial.id)
        rules = core.trial_rules(self._trial_links, trial.id)
        if not events:
            ttk.Label(
                events_frame,
                text=(
                    "No events planned yet — click “Add event…” to attach a "
                    "map · condition · day/time slot, or “Map/condition…” to "
                    "match slots automatically."
                ),
                style="CardMuted.TLabel",
            ).pack(anchor="w")
        else:
            live, upcoming, past = self._group_trial_events(events, now)
            events_header = ttk.Frame(events_frame, style="Card.TFrame")
            events_header.pack(fill="x", pady=(0, 2))
            ttk.Label(
                events_header,
                text=f"PLANNED EVENTS ({len(events)})",
                style="CardMuted.TLabel",
            ).pack(side="left")
            ttk.Button(
                events_header,
                text="Clear all events",
                style="Card.TButton",
                command=lambda item=trial: self.clear_trial_events(item.id),
                takefocus=False,
            ).pack(side="right")
            for occurrence_key in live:
                self._build_trial_event_row(events_frame, trial.id, occurrence_key, now)
            self._build_trial_event_group(
                events_frame, trial.id, "upcoming", upcoming, now
            )
            self._build_trial_event_group(events_frame, trial.id, "past", past, now)

        if rules:
            rules_frame = ttk.Frame(card, style="Card.TFrame")
            rules_frame.grid(
                row=events_row + 1, column=0, columnspan=3, sticky="ew", pady=(8, 0)
            )
            rules_header = ttk.Frame(rules_frame, style="Card.TFrame")
            rules_header.pack(fill="x", pady=(0, 2))
            ttk.Label(
                rules_header,
                text=f"CONDITION RULES ({len(rules)})",
                style="CardMuted.TLabel",
            ).pack(side="left")
            ttk.Button(
                rules_header,
                text="Clear rules",
                style="Card.TButton",
                command=lambda item=trial: self.clear_trial_rules(item.id),
                takefocus=False,
            ).pack(side="right")
            for rule in rules:
                row = ttk.Frame(rules_frame, style="Card.TFrame")
                row.pack(fill="x", pady=1)
                ttk.Label(
                    row, text=core.format_trial_rule(rule), style="Card.TLabel"
                ).pack(side="left")
                ttk.Button(
                    row,
                    text="✕",
                    width=3,
                    style="Card.TButton",
                    command=lambda item=trial.id, value=rule: self.remove_trial_rule(
                        item, value
                    ),
                    takefocus=False,
                ).pack(side="right")
            count = len(core.matching_occurrences(self._all_occurrences(), rules, now))
            if count:
                hint = (
                    f"Matches {count} upcoming/live slot{'' if count == 1 else 's'} "
                    "— shown on the schedule automatically."
                )
            else:
                hint = "No upcoming slot matches these rules right now."
            ttk.Label(rules_frame, text=hint, style="CardMuted.TLabel").pack(
                anchor="w", pady=(2, 0)
            )

    def _group_trial_events(
        self, events: Sequence[str], now: datetime
    ) -> tuple[list[str], list[str], list[str]]:
        """Split planned events into (live, upcoming, past) keeping time order."""
        live: list[str] = []
        upcoming: list[str] = []
        past: list[str] = []
        for occurrence_key in events:
            _region, occurrence = self._lookup_occurrence(occurrence_key)
            if occurrence is None:
                past.append(occurrence_key)
                continue
            status = occurrence.status(now)
            if status == "live":
                live.append(occurrence_key)
            elif status == "upcoming":
                upcoming.append(occurrence_key)
            else:
                past.append(occurrence_key)
        return live, upcoming, past

    def toggle_trial_event_group(self, trial_id: str, category: str) -> None:
        token = (trial_id, category)
        if token in self._trial_event_expanded:
            self._trial_event_expanded.discard(token)
        else:
            self._trial_event_expanded.add(token)
        self._mark_dirty("trials")
        if self._current_tab == "trials":
            self._render_active()

    def _build_trial_event_group(
        self,
        parent: tk.Misc,
        trial_id: str,
        category: str,
        keys: Sequence[str],
        now: datetime,
    ) -> None:
        if not keys:
            return
        expanded = (trial_id, category) in self._trial_event_expanded
        count = len(keys)
        plural = "" if count == 1 else "s"
        verb = "Hide" if expanded else "Show"
        arrow = "▾" if expanded else "▸"
        ttk.Button(
            parent,
            text=f"{arrow} {verb} {category} event{plural} ({count})",
            style="Card.TButton",
            command=lambda item=trial_id, cat=category: self.toggle_trial_event_group(
                item, cat
            ),
            takefocus=False,
        ).pack(anchor="w", pady=(2, 2))
        if expanded:
            for occurrence_key in keys:
                self._build_trial_event_row(parent, trial_id, occurrence_key, now)

    @staticmethod
    def _trial_event_style(occurrence: core.Occurrence | None, now: datetime) -> str:
        if occurrence is None or occurrence.end <= now:
            return "CardMuted.TLabel"
        if occurrence.status(now) == "live":
            return "CardLive.TLabel"
        return "Card.TLabel"

    def _build_trial_event_row(
        self, parent: tk.Misc, trial_id: str, occurrence_key: str, now: datetime
    ) -> None:
        row = ttk.Frame(parent, style="Card.TFrame")
        row.pack(fill="x", pady=1)
        region, occurrence = self._lookup_occurrence(occurrence_key)
        live = occurrence is not None and occurrence.status(now) == "live"
        if live:
            ttk.Label(row, text="LIVE", style="BadgeLive.TLabel").pack(
                side="left", padx=(0, 6)
            )
        text_var = tk.StringVar(
            value=self._event_slot_text(occurrence_key, occurrence, now, region)
        )
        ttk.Label(
            row,
            textvariable=text_var,
            style=self._trial_event_style(occurrence, now),
        ).pack(side="left")
        ttk.Button(
            row,
            text="✕",
            width=3,
            style="Card.TButton",
            command=lambda key=occurrence_key, item=trial_id: self.detach_trial_event(item, key),
            takefocus=False,
        ).pack(side="right")

        def update_text(
            var: tk.StringVar = text_var,
            key: str = occurrence_key,
            occ: core.Occurrence | None = occurrence,
            occ_region: str | None = region,
        ) -> None:
            var.set(self._event_slot_text(key, occ, self._now(), occ_region))

        self._tick_updaters["trials"].append(update_text)

    # --------------------------------------------------------------- summary

    def _summary_trials(self, feed: core.TrialFeed) -> tuple[core.Trial, ...]:
        for week in feed.weeks:
            if week.state == "active" and week.trials:
                return week.trials
        if feed.active:
            return feed.active
        for week in feed.weeks:
            if week.state == "upcoming" and week.trials:
                return week.trials
        return ()

    def _summary_totals_text(self, trials: Sequence[core.Trial]) -> str:
        total_points = 0
        goals_reached = 0
        goals_total = 0
        for trial in trials:
            points = int(self._trial_points.get(trial.id, 0))
            progress = core.trial_progress(points, trial.milestones)
            total_points += progress.points
            goals_reached += len(progress.reached)
            goals_total += len(progress.milestones)
        parts = [f"{total_points:,} pts total"]
        if goals_total:
            parts.append(f"{goals_reached} of {goals_total} goals reached")
        return " · ".join(parts)

    def _summary_info_text(
        self, feed: core.TrialFeed | None, trials: Sequence[core.Trial], now: datetime
    ) -> str:
        parts: list[str] = []
        if feed is not None and feed.active_window_end is not None:
            if feed.active_window_end > now:
                local_end = core.to_local(feed.active_window_end)
                parts.append(
                    f"window ends {core.format_day_label(local_end.date())} "
                    f"{local_end:%H:%M} local "
                    f"(in {core.format_countdown(feed.active_window_end - now)})"
                )
            else:
                parts.append("current window has ended")
        parts.append(self._summary_totals_text(trials))
        return " · ".join(parts)

    def _compact_progress_text(self, progress: core.TrialProgress) -> str:
        points = f"{progress.points:,}"
        if not progress.milestones:
            return f"{points} pts"
        if progress.complete:
            return f"{points} pts · all goals ✓"
        return (
            f"{points} pts · next goal {progress.next_milestone:,} "
            f"({progress.remaining:,} to go)"
        )

    @staticmethod
    def _summary_image_size(available: int, count: int) -> tuple[int, int]:
        """Artwork size (w, h) that fits ``count`` cards in one row of ``available`` px."""
        count = max(1, int(count))
        usable = int(available) - SUMMARY_CARD_OVERHEAD * count
        width = max(
            SUMMARY_IMAGE_MIN_WIDTH,
            min(SUMMARY_IMAGE_MAX_WIDTH, int(usable / count)),
        )
        height = int(round(width * SUMMARY_IMAGE_ASPECT))
        return width, height

    def _summary_available_width(self) -> int:
        """Width of the Summary tab’s content area (with a sane pre-map fallback)."""
        try:
            canvas_width = int(self._summary_scroll.canvas.winfo_width())
        except tk.TclError:
            canvas_width = 1
        if canvas_width > 40:
            return canvas_width - 4
        try:
            notebook_width = int(self._notebook.winfo_width())
        except tk.TclError:
            notebook_width = 0
        if notebook_width > 200:
            return notebook_width - 20
        return 900

    def _on_summary_canvas_configure(self, event: Any) -> None:
        if self._current_tab != "summary":
            return
        if abs(int(event.width) - 4 - self._summary_rendered_width) < 16:
            return
        if self._summary_resize_job is not None:
            try:
                self.after_cancel(self._summary_resize_job)
            except (tk.TclError, ValueError):
                pass
        self._summary_resize_job = self.after(
            SUMMARY_RESIZE_DELAY_MS, self._apply_summary_resize
        )

    def _apply_summary_resize(self) -> None:
        self._summary_resize_job = None
        if self._current_tab == "summary":
            self._render_tab("summary")

    def _render_summary(self) -> None:
        body = self._summary_body
        if self._summary_resize_job is not None:
            try:
                self.after_cancel(self._summary_resize_job)
            except (tk.TclError, ValueError):
                pass
            self._summary_resize_job = None
        self._clear_children(body)
        self._tick_updaters["summary"] = []
        self._summary_image_labels = {}
        self._summary_grid = None
        now = self._now()
        header = ttk.Frame(body, padding=(10, 8, 10, 2))
        header.pack(fill="x")
        ttk.Label(header, text="THIS WEEK'S SUMMARY", style="Heading.TLabel").pack(
            side="left"
        )
        ttk.Button(
            header, text="⟳ Refresh", command=lambda: self.refresh(force=True)
        ).pack(side="right")
        ttk.Label(
            body,
            text="Trial data & images: MetaForge — metaforge.app/arc-raiders",
            style="Muted.TLabel",
        ).pack(anchor="w", padx=10, pady=(0, 2))
        if self._trials_feed is None:
            if self._trials_error:
                self._empty_message(
                    body,
                    "Could not load weekly trials:\n"
                    + self._trials_error
                    + "\n\nPress ⟳ Refresh (or F5) to try again.",
                )
            else:
                self._empty_message(body, "Loading weekly trials…")
            return
        feed = self._trials_feed
        trials = self._summary_trials(feed)
        if not trials:
            self._empty_message(body, "No weekly trials in the feed right now.")
            return
        info_var = tk.StringVar(value=self._summary_info_text(feed, trials, now))
        ttk.Label(body, textvariable=info_var, style="Muted.TLabel").pack(
            anchor="w", padx=10, pady=(2, 0)
        )

        def update_info(
            var: tk.StringVar = info_var,
            feed_ref: core.TrialFeed | None = feed,
            items: tuple[core.Trial, ...] = trials,
        ) -> None:
            var.set(self._summary_info_text(feed_ref, items, self._now()))

        self._tick_updaters["summary"].append(update_info)
        if self._trials_error:
            ttk.Label(
                body,
                text="⚠ " + self._trials_error + " — showing the last good data",
                style="Error.TLabel",
            ).pack(anchor="w", padx=10, pady=(2, 0))
        available = self._summary_available_width()
        image_size = self._summary_image_size(available, len(trials))
        self._summary_rendered_width = available
        grid = ttk.Frame(body, style="Bg.TFrame")
        grid.pack(fill="x", padx=2, pady=(6, 8))
        self._summary_grid = grid
        grid.rowconfigure(0, weight=1)
        for column in range(len(trials)):
            grid.columnconfigure(column, weight=1, uniform="summary")
        for index, trial in enumerate(trials):
            self._build_summary_card(grid, trial, now, image_size).grid(
                row=0, column=index, sticky="ns", padx=6, pady=6
            )

    @staticmethod
    def _spaced_type(kind: str) -> str:
        """“DamageWhileStandingOnArc” → “Damage While Standing On Arc” (wraps in narrow cards)."""
        return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", kind)

    def _build_summary_card(
        self,
        parent: tk.Misc,
        trial: core.Trial,
        now: datetime,
        image_size: tuple[int, int] = (190, 290),
    ) -> ttk.Frame:
        card = ttk.Frame(parent, style="Card.TFrame", padding=(10, 10))
        card.columnconfigure(0, weight=1)
        points = int(self._trial_points.get(trial.id, 0))
        progress = core.trial_progress(points, trial.milestones)
        image_width, image_height = image_size
        # Pack the button first with side="bottom" so it sits on the same
        # bottom line in every card when the row stretches them to one height.
        ttk.Button(
            card,
            text=f"Points: {progress.points:,}" if progress.points else "Set points…",
            style="Card.TButton",
            command=lambda item=trial: self.open_points_dialog(item),
            takefocus=False,
        ).pack(side="bottom", anchor="w", pady=(8, 0))

        photo = self._photo_cache.get_scored(
            trial.image_url,
            (image_width, image_height),
            points,
            len(progress.reached),
        )
        if photo is not None:
            image_label = ttk.Label(
                card, image=photo, style="Card.TLabel", cursor="hand2"
            )
            image_label.bind(
                "<Button-1>", lambda _event, item=trial: self.open_points_dialog(item)
            )
            image_label.pack(anchor="center")
            self._summary_image_labels[trial.id] = image_label
        else:
            ttk.Label(card, text="⚑", style="CardTitle.TLabel").pack(
                anchor="center", pady=(20, 20)
            )

        ttk.Label(
            card,
            text=trial.name,
            style="CardTitle.TLabel",
            justify="left",
            wraplength=image_width,
        ).pack(anchor="w", pady=(8, 0))
        meta_parts: list[str] = []
        if trial.type:
            meta_parts.append(self._spaced_type(trial.type))
        if trial.multiplier is not None:
            meta_parts.append(f"×{trial.multiplier:g}")
        if meta_parts:
            ttk.Label(
                card,
                text=" · ".join(meta_parts),
                style="CardMuted.TLabel",
                justify="left",
                wraplength=image_width,
            ).pack(anchor="w", pady=(2, 0))
        if progress.target is not None:
            ttk.Progressbar(
                card,
                style="Live.Horizontal.TProgressbar",
                maximum=progress.target,
                value=min(progress.points, progress.target),
                length=max(60, image_width - 20),
            ).pack(anchor="w", fill="x", pady=(6, 0))
        ttk.Label(
            card,
            text=self._compact_progress_text(progress),
            style="CardMuted.TLabel",
            justify="left",
            wraplength=image_width,
        ).pack(anchor="w", pady=(4, 0))
        events = core.trial_events(self._trial_links, trial.id)
        rules = core.trial_rules(self._trial_links, trial.id)
        planned_parts: list[str] = []
        if events:
            planned_parts.append(
                f"{len(events)} event{'' if len(events) == 1 else 's'} planned"
            )
        if rules:
            planned_parts.append(f"{len(rules)} rule{'' if len(rules) == 1 else 's'}")
        events_text = " · ".join(planned_parts) if planned_parts else "No events planned"
        ttk.Label(card, text=events_text, style="CardMuted.TLabel").pack(
            anchor="w", pady=(4, 0)
        )
        return card

    # -------------------------------------------------------------- renderers

    @staticmethod
    def _snippet(text: str, limit: int = 90) -> str:
        flat = " ".join(text.split())
        return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"

    def _empty_message(self, body: tk.Misc, text: str) -> None:
        ttk.Label(body, text=text, style="Empty.TLabel", justify="left").pack(
            anchor="w", padx=16, pady=20
        )

    def _loading_message(self) -> str:
        if self._last_error:
            return (
                "Could not load map conditions:\n"
                + self._last_error
                + "\n\nPress ⟳ Refresh (or F5) to try again."
            )
        return "Loading map conditions…"

    def _next_line_text(
        self, occurrence: core.Occurrence, now: datetime, within_window: bool = True
    ) -> str:
        local_start = core.to_local(occurrence.start)
        day = ""
        if local_start.date() != core.to_local(now).date():
            day = core.format_day_label(local_start.date()) + " "
        text = (
            f"Next: {occurrence.condition_name} · {day}"
            f"{core.format_time_range(occurrence.start, occurrence.end)}"
            f" · {core.countdown_text(occurrence, now)}"
        )
        if not within_window:
            label = core.WINDOW_LABELS.get(self._filters.window, self._filters.window)
            text += f" — outside the “{label}” window"
        return text

    def _render_live(self) -> None:
        body = self._live_body
        self._clear_children(body)
        self._tick_updaters["live"] = []
        if self._payload is None:
            self._empty_message(body, self._loading_message())
            return
        if not self._occurrences:
            region_label = core.REGION_LABELS.get(self._region, self._region)
            self._empty_message(
                body, f"No conditions for {region_label} in the current API window."
            )
            return
        if self._filters.maps is not None and not self._filters.maps:
            self._empty_message(
                body, "No maps selected — tick at least one map under MAPS in the sidebar."
            )
            return
        if self._filters.conditions is not None and not self._filters.conditions:
            self._empty_message(
                body,
                "No conditions selected — tick at least one condition under CONDITIONS "
                "in the sidebar.",
            )
            return
        now = self._now()
        base_filters = dataclasses.replace(self._filters, window="all")
        matching = core.apply_filters(
            self._occurrences, base_filters, now, self._favorites, self._notes
        )
        feed_maps = core.available_maps(self._occurrences)
        if self._filters.maps is None:
            shown_maps = list(feed_maps)
        else:
            selected = set(self._filters.maps)
            shown_maps = [name for name in feed_maps if name in selected]
        if not shown_maps:
            self._empty_message(
                body, "None of the selected maps appear in the current API window."
            )
            return

        by_map: dict[str, list[core.Occurrence]] = defaultdict(list)
        for occ in matching:
            by_map[occ.map_name].append(occ)

        header = ttk.Frame(body, padding=(10, 8, 10, 2))
        header.pack(fill="x")
        ttk.Label(header, text="LIVE NOW & NEXT UP", style="Heading.TLabel").pack(side="left")
        ttk.Label(
            header,
            text="one row per map · live cards ignore the time window; “Next” respects it",
            style="Muted.TLabel",
        ).pack(side="left", padx=(10, 0))

        for index, map_name in enumerate(shown_maps):
            self._build_live_row(body, map_name, by_map.get(map_name, []), now)
            if index < len(shown_maps) - 1:
                tk.Frame(body, bg=COLORS["border"], height=1).pack(
                    fill="x", padx=10, pady=(8, 0)
                )

    def _build_live_row(
        self, body: tk.Misc, map_name: str, items: list[core.Occurrence], now: datetime
    ) -> None:
        live = [occ for occ in items if occ.status(now) == "live"]
        upcoming = sorted(
            (occ for occ in items if occ.status(now) == "upcoming"), key=core.sort_key
        )
        next_occ = upcoming[0] if upcoming else None

        row = ttk.Frame(body, padding=(10, 8, 10, 8))
        row.pack(fill="x", padx=8, pady=(8, 0))
        row.columnconfigure(1, weight=1)
        ttk.Label(
            row, text=map_name, style="MapName.TLabel", width=18, anchor="w"
        ).grid(row=0, column=0, sticky="nw", padx=(0, 10))
        content = ttk.Frame(row)
        content.grid(row=0, column=1, sticky="ew")

        if live:
            for occ in live:
                self._build_live_card(content, occ, now)
        else:
            ttk.Label(
                content, text="Nothing active right now", style="Muted.TLabel"
            ).pack(anchor="w", pady=(2, 0))

        if next_occ is not None:
            within = core.matches_window(next_occ, self._filters.window, now)
            next_var = tk.StringVar(value=self._next_line_text(next_occ, now, within))
            ttk.Label(content, textvariable=next_var, style="Muted.TLabel").pack(
                anchor="w", pady=(6, 0)
            )

            def update_next(
                var: tk.StringVar = next_var, occ: core.Occurrence = next_occ
            ) -> None:
                moment = self._now()
                inside = core.matches_window(occ, self._filters.window, moment)
                var.set(self._next_line_text(occ, moment, inside))

            self._tick_updaters["live"].append(update_next)
        else:
            ttk.Label(
                content,
                text="No further matching conditions in the API window",
                style="Muted.TLabel",
            ).pack(anchor="w", pady=(6, 0))

    def _build_live_card(
        self, parent: tk.Misc, occ: core.Occurrence, now: datetime
    ) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=(10, 8))
        card.pack(fill="x", pady=3)

        top = ttk.Frame(card, style="Card.TFrame")
        top.pack(fill="x")
        ttk.Label(top, text=occ.kind.upper(), style=badge_style(occ.kind)).pack(side="left")
        ttk.Label(top, text=occ.condition_name, style="CardTitle.TLabel").pack(
            side="left", padx=(8, 0)
        )
        ttk.Label(
            top,
            text=core.format_time_range(occ.start, occ.end),
            style="CardMuted.TLabel",
        ).pack(side="left", padx=(10, 0))
        self._note_button(top, occ.key).pack(side="right")
        self._star_button(top, occ.key).pack(side="right", padx=(0, 6))
        self._trial_button(top, occ.key).pack(side="right", padx=(0, 6))

        bottom = ttk.Frame(card, style="Card.TFrame")
        bottom.pack(fill="x", pady=(6, 0))
        progress = ttk.Progressbar(
            bottom,
            style="Live.Horizontal.TProgressbar",
            maximum=1000,
            value=int(core.progress_fraction(occ, now) * 1000),
            length=200,
        )
        progress.pack(side="left")
        countdown_var = tk.StringVar(value=core.countdown_text(occ, now))
        ttk.Label(bottom, textvariable=countdown_var, style="CardMuted.TLabel").pack(
            side="left", padx=(10, 0)
        )
        note = self._notes.get(occ.key, "").strip()
        if note:
            ttk.Label(
                bottom, text=f"✎ {self._snippet(note, 70)}", style="CardNote.TLabel"
            ).pack(side="left", padx=(12, 0))

        def update_countdown(
            var: tk.StringVar = countdown_var, item: core.Occurrence = occ
        ) -> None:
            var.set(core.countdown_text(item, self._now()))

        def update_progress(
            bar: ttk.Progressbar = progress, item: core.Occurrence = occ
        ) -> None:
            bar.configure(value=int(core.progress_fraction(item, self._now()) * 1000))

        self._tick_updaters["live"].append(update_countdown)
        self._tick_updaters["live"].append(update_progress)
        chips = self._trial_chips(card, occ.key)
        if chips is not None:
            chips.pack(fill="x", pady=(6, 0))

    def _render_schedule(self) -> None:
        body = self._schedule_body
        self._clear_children(body)
        self._tick_updaters["schedule"] = []
        if self._payload is None:
            self._empty_message(body, self._loading_message())
            return
        now = self._now()
        filtered = core.apply_filters(
            self._occurrences, self._filters, now, self._favorites, self._notes
        )
        if not filtered:
            explanation = core.explain_empty(
                self._occurrences, self._filters, now, self._favorites, self._notes
            )
            self._render_empty_schedule(body, explanation)
            return

        slots = core.group_slots(filtered)
        header = ttk.Frame(body, padding=(10, 8, 10, 0))
        header.pack(fill="x")
        count = len(filtered)
        ttk.Label(
            header,
            text=f"{count} matching occurrence{'' if count == 1 else 's'}",
            style="Heading.TLabel",
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            header,
            text=core.describe_filters(
                self._filters, len(self._map_names), len(self._cond_names)
            ),
            style="Muted.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        for day, day_slots in core.group_days(slots):
            day_frame = ttk.Frame(body, padding=(10, 14, 10, 2))
            day_frame.pack(fill="x")
            ttk.Label(
                day_frame, text=core.format_day_label(day), style="Day.TLabel"
            ).pack(side="left")
            for slot in day_slots:
                self._render_slot(body, slot, now)

    def _render_empty_schedule(
        self, body: tk.Misc, explanation: core.EmptyExplanation
    ) -> None:
        frame = ttk.Frame(body, padding=(16, 20, 16, 12))
        frame.pack(anchor="w", fill="x")
        ttk.Label(
            frame, text=explanation.text, style="Empty.TLabel", justify="left"
        ).pack(anchor="w")
        ttk.Label(
            frame,
            text=core.describe_filters(
                self._filters, len(self._map_names), len(self._cond_names)
            ),
            style="Muted.TLabel",
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        if explanation.suggest_all_upcoming:
            ttk.Button(
                frame, text="Show all upcoming", command=self._show_all_upcoming
            ).pack(anchor="w", pady=(10, 0))

    def _show_all_upcoming(self) -> None:
        self._window_var.set("upcoming")
        self._on_filter_widget_changed()

    def _render_slot(self, parent: tk.Misc, slot: core.Slot, now: datetime) -> None:
        status = slot.status(now)
        head = ttk.Frame(parent, padding=(12, 10, 10, 2))
        head.pack(fill="x")
        ttk.Label(
            head, text=core.format_time_range(slot.start, slot.end), style="Slot.TLabel"
        ).pack(side="left")
        if status == "live":
            ttk.Label(head, text="LIVE", style="BadgeLive.TLabel").pack(side="left", padx=(8, 0))
        elif status == "ended":
            ttk.Label(head, text="ENDED", style="BadgeEnded.TLabel").pack(side="left", padx=(8, 0))
        countdown_var = tk.StringVar(value=core.slot_countdown_text(slot, now))
        ttk.Label(head, textvariable=countdown_var, style="Muted.TLabel").pack(
            side="left", padx=(8, 0)
        )

        def update_slot(var: tk.StringVar = countdown_var, item: core.Slot = slot) -> None:
            var.set(core.slot_countdown_text(item, self._now()))

        self._tick_updaters["schedule"].append(update_slot)

        for occ in slot.items:
            self._build_schedule_card(parent, occ, now)

    def _build_schedule_card(
        self, parent: tk.Misc, occ: core.Occurrence, now: datetime
    ) -> None:
        status = occ.status(now)
        title_style = "CardTitle.TLabel" if status != "ended" else "CardTitleDim.TLabel"
        muted_style = "CardMuted.TLabel" if status != "ended" else "CardMutedDim.TLabel"

        card = ttk.Frame(parent, style="Card.TFrame", padding=(12, 8))
        card.pack(fill="x", padx=10, pady=3)
        card.columnconfigure(0, weight=1)

        top = ttk.Frame(card, style="Card.TFrame")
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(2, weight=1)
        ttk.Label(top, text=occ.kind.upper(), style=badge_style(occ.kind)).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(top, text=occ.condition_name, style=title_style).grid(
            row=0, column=1, sticky="w", padx=(8, 0)
        )
        countdown_var = tk.StringVar(value=core.countdown_text(occ, now))
        ttk.Label(top, textvariable=countdown_var, style=muted_style).grid(
            row=0, column=2, sticky="e", padx=(10, 8)
        )
        trial_button = self._trial_button(top, occ.key)
        trial_button.grid(row=0, column=3, sticky="e")
        note_button = self._note_button(top, occ.key)
        note_button.grid(row=0, column=4, sticky="e", padx=(6, 0))
        star_button = self._star_button(top, occ.key)
        star_button.grid(row=0, column=5, sticky="e", padx=(6, 0))

        meta = ttk.Frame(card, style="Card.TFrame")
        meta.grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(
            meta,
            text=f"{occ.map_name} · {core.format_time_range(occ.start, occ.end)}",
            style=muted_style,
        ).pack(side="left")

        next_row = 2
        chips = self._trial_chips(card, occ.key)
        if chips is not None:
            chips.grid(row=next_row, column=0, sticky="w", pady=(4, 0))
            next_row += 1

        note = self._notes.get(occ.key, "").strip()
        if note:
            ttk.Label(
                card, text=f"✎ {self._snippet(note, 110)}", style="CardNote.TLabel"
            ).grid(row=next_row, column=0, sticky="w", pady=(4, 0))

        def update_countdown(
            var: tk.StringVar = countdown_var, item: core.Occurrence = occ
        ) -> None:
            var.set(core.countdown_text(item, self._now()))

        self._tick_updaters["schedule"].append(update_countdown)

    def _render_saved(self) -> None:
        body = self._saved_body
        self._clear_children(body)
        self._tick_updaters["saved"] = []
        self._update_saved_count()
        if not self._favorites:
            self._empty_message(
                body,
                "No saved slots yet.\n\n"
                "• Click “☆ Save” on a card to remember that exact day/time slot.\n"
                "• Click “Note…” to attach a note to it.\n"
                "• Saved slots and notes appear here and are stored locally.",
            )
            return
        now = self._now()
        header = ttk.Frame(body, padding=(10, 8, 10, 0))
        header.pack(fill="x")
        ttk.Label(header, text="SAVED SLOTS & NOTES", style="Heading.TLabel").pack(
            side="left"
        )
        for key in sorted(
            self._favorites, key=lambda item: self._saved_sort_key(item, now)
        ):
            self._build_saved_card(body, key, now)

    def _saved_sort_key(self, key: str, now: datetime) -> tuple[int, float, str]:
        """Live/upcoming saved slots first (soonest first), then the rest."""
        try:
            _, _, start = core.split_occurrence_key(key)
        except ValueError:
            return (2, 0.0, key)
        _, occurrence = self._resolve_favorite(key)
        stamp = start.timestamp()
        if occurrence is not None and occurrence.end > now:
            return (0, stamp, key)
        return (1, -stamp, key)

    def _saved_status_text(
        self,
        key: str,
        occurrence: core.Occurrence | None,
        now: datetime,
        region: str | None = None,
    ) -> str:
        try:
            _, _, start = core.split_occurrence_key(key)
        except ValueError:
            return "Unrecognised saved entry"
        # Every slot with a known region shows it, so slots saved for another
        # region are not mistaken for slots that dropped out of the window.
        region_label = (
            core.REGION_LABELS.get(region, region) if region is not None else None
        )
        if occurrence is None:
            local = core.to_local(start)
            text = f"{core.format_day_label(local.date())} {local:%H:%M} local"
            if region_label is not None:
                return f"{text} · {region_label}"
            return f"{text} · no longer in the current API window"
        local_start = core.to_local(occurrence.start)
        text = (
            f"{core.format_day_label(local_start.date())} "
            f"{core.format_time_range(occurrence.start, occurrence.end)}"
            f" · {core.countdown_text(occurrence, now)}"
        )
        if region_label is not None:
            return f"{text} · {region_label}"
        return text

    def _build_saved_card(self, parent: tk.Misc, key: str, now: datetime) -> None:
        try:
            map_name, condition, _ = core.split_occurrence_key(key)
        except ValueError:
            return
        region, occurrence = self._resolve_favorite(key)
        kind = occurrence.kind if occurrence is not None else self._kind_for_key(key, region)
        note = self._notes.get(key, "").strip()

        card = ttk.Frame(parent, style="Card.TFrame", padding=(12, 10))
        card.pack(fill="x", padx=10, pady=4)
        card.columnconfigure(1, weight=1)

        ttk.Label(card, text=kind.upper(), style=badge_style(kind)).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(card, text=condition, style="CardTitle.TLabel").grid(
            row=0, column=1, sticky="w", padx=(8, 0)
        )
        ttk.Label(card, text=map_name, style="CardMuted.TLabel").grid(
            row=1, column=1, sticky="w", padx=(8, 0)
        )

        actions = ttk.Frame(card, style="Card.TFrame")
        actions.grid(row=0, column=2, rowspan=2, sticky="ne")
        ttk.Button(
            actions,
            text="Edit note…",
            style="Card.TButton",
            command=lambda k=key: self.open_note_dialog(k),
            takefocus=False,
        ).pack(side="left")
        ttk.Button(
            actions,
            text="Remove ★",
            style="Card.TButton",
            command=lambda k=key: self.toggle_favorite(k),
            takefocus=False,
        ).pack(side="left", padx=(6, 0))

        status_var = tk.StringVar(
            value=self._saved_status_text(key, occurrence, now, region)
        )
        ttk.Label(card, textvariable=status_var, style="CardMuted.TLabel").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )

        def update_status(
            var: tk.StringVar = status_var,
            item: core.Occurrence | None = occurrence,
            saved_key: str = key,
            saved_region: str | None = region,
        ) -> None:
            var.set(
                self._saved_status_text(saved_key, item, self._now(), saved_region)
            )

        self._tick_updaters["saved"].append(update_status)

        note_label = ttk.Label(
            card,
            text=("✎ " + note) if note else "No note yet — click “Edit note…” to add one.",
            style="CardNote.TLabel" if note else "CardMuted.TLabel",
            justify="left",
            wraplength=620,
        )
        note_label.grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._bind_wraplength(card, note_label)

    @staticmethod
    def _bind_wraplength(container: tk.Misc, label: ttk.Label, margin: int = 56) -> None:
        def on_configure(
            event: tk.Event, lbl: ttk.Label = label, gap: int = margin
        ) -> None:
            try:
                current = int(float(lbl.cget("wraplength") or 0))
            except (ValueError, tk.TclError):
                current = 0
            width = max(event.width - gap, 180)
            if abs(current - width) > 12:
                try:
                    lbl.configure(wraplength=width)
                except tk.TclError:
                    pass

        container.bind("<Configure>", on_configure, add="+")


def _widget_alive(widget: tk.Misc) -> bool:
    try:
        return bool(widget.winfo_exists())
    except tk.TclError:
        return False


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()









