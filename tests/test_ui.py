"""UI tests that need a display; skipped automatically when Tk cannot open one."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import tkinter as tk
from tkinter import ttk

from arc_conditions import core, ui

UTC = timezone.utc


def _display_available() -> bool:
    try:
        root = tk.Tk()
        root.withdraw()
        root.destroy()
        return True
    except tk.TclError:
        return False


HAS_DISPLAY = _display_available()


@unittest.skipUnless(HAS_DISPLAY, "Tk display not available")
class UiTests(unittest.TestCase):
    def setUp(self):
        self._config = tempfile.TemporaryDirectory(prefix="arc-ui-test-")
        self._old_xdg = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self._config.name
        self.addCleanup(self._restore_env)
        self.moment = datetime.now(UTC)
        self.payload = self._make_payload()
        self.app = ui.App(fetcher=lambda **kwargs: self.payload, autostart=False)
        self.addCleanup(self._destroy_app)
        self.app._on_fetch_done(self.payload, None)
        self.app.update()
        self.app.update_idletasks()

    def _restore_env(self) -> None:
        if self._old_xdg is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._old_xdg
        self._config.cleanup()

    def _destroy_app(self) -> None:
        try:
            self.app.destroy()
        except tk.TclError:
            pass

    def _make_payload(self) -> dict:
        def iso(delta: timedelta) -> str:
            return (self.moment + delta).strftime("%Y-%m-%dT%H:%M:%S.000Z")

        def entry(
            kind: str, condition: str, map_name: str, start: timedelta, end: timedelta
        ) -> dict:
            return {
                "type": kind,
                "conditionName": condition,
                "mapDisplayName": map_name,
                "regions": {"europe": {"start": iso(start), "end": iso(end)}},
            }

        minutes = timedelta(minutes=20)
        hours = timedelta(hours=1)
        return {
            "conditions": [
                entry("minor", "Bird City", "Buried City", -minutes, 2 * minutes),
                entry("major", "Snowblind", "Pendola Pass", hours, 2 * hours),
                entry("major", "Ceasefire", "Pendola Pass", 9 * hours, 10 * hours),
                entry("major", "Ceasefire", "Pendola Pass", 11 * hours, 12 * hours),
                entry("major", "Night Raid", "Stella Montis", -2 * hours, -hours),
                entry("major", "Night Raid", "Stella Montis", 9 * hours, 10 * hours),
            ]
        }

    # ----------------------------------------------------------- helpers

    @staticmethod
    def _texts(widget: tk.Misc) -> list[str]:
        found: list[str] = []
        for child in widget.winfo_children():
            try:
                text = child.cget("text")
            except Exception:
                text = None
            if text:
                found.append(str(text))
            found.extend(UiTests._texts(child))
        return found

    @staticmethod
    def _buttons(widget: tk.Misc) -> list[ttk.Button]:
        found: list[ttk.Button] = []
        for child in widget.winfo_children():
            if isinstance(child, ttk.Button):
                found.append(child)
            found.extend(UiTests._buttons(child))
        return found

    def _checkboxes(self) -> list[ttk.Checkbutton]:
        boxes: list[ttk.Checkbutton] = []

        def walk(widget: tk.Misc) -> None:
            for child in widget.winfo_children():
                if isinstance(child, ttk.Checkbutton):
                    boxes.append(child)
                walk(child)

        walk(self.app._sidebar_scroll.body)
        return boxes

    def _checkbox_groups(self):
        map_ids = {str(var) for var in self.app._map_vars.values()}
        cond_ids = {str(var) for var in self.app._cond_vars.values()}
        maps: dict[str, ttk.Checkbutton] = {}
        conds: dict[str, ttk.Checkbutton] = {}
        others: dict[str, ttk.Checkbutton] = {}
        for box in self._checkboxes():
            variable = str(box.cget("variable"))
            if variable in map_ids:
                maps[box.cget("text")] = box
            elif variable in cond_ids:
                conds[box.cget("text")] = box
            else:
                others[variable] = box
        return maps, conds, others

    def _click(self, widget: tk.Misc) -> None:
        """Click a widget like a real mouse would, via the widget under the pointer."""
        self.app.update_idletasks()
        x = widget.winfo_rootx() + min(12, widget.winfo_width() // 2)
        y = widget.winfo_rooty() + widget.winfo_height() // 2
        target = self.app.winfo_containing(x, y)
        self.assertIs(
            target, widget, f"{widget.cget('text')!r} is not clickable at ({x}, {y})"
        )
        for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>"):
            target.event_generate(
                sequence, x=x - target.winfo_rootx(), y=y - target.winfo_rooty()
            )
        self.app.update()

    # ------------------------------------------------------------- tests

    def test_tk_appname_is_unique(self):
        self.assertEqual(self.app.tk.call("tk", "appname"), "arcraiders-conditions")

    def test_window_icon_is_loaded(self):
        self.assertGreaterEqual(len(self.app._icon_images), 2)
        self.assertEqual(self.app._icon_images[0].width(), 64)
        self.assertEqual(self.app._icon_images[1].width(), 32)

    @unittest.skipUnless(
        shutil.which("xdotool") and shutil.which("xprop"), "xdotool/xprop not installed"
    )
    def test_x11_window_class_and_icon_are_not_generic(self):
        if self.app.tk.call("tk", "windowingsystem") != "x11":
            self.skipTest("not an X11 windowing system")
        self.app.title("Arc Raiders Ui Test Window")
        self.app.update()
        ids = subprocess.run(
            ["xdotool", "search", "--name", "Arc Raiders Ui Test Window"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.split()
        self.assertTrue(ids, "window not found by xdotool")
        props = subprocess.run(
            ["xprop", "-id", ids[0], "WM_CLASS", "_NET_WM_ICON"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        self.assertIn('"arcraiders-conditions"', props)
        self.assertNotIn('"Tk"', props)
        self.assertIn("_NET_WM_ICON", props)

    def test_all_filter_checkboxes_are_visible_at_default_size(self):
        side = self.app._sidebar_scroll
        self.assertGreaterEqual(side.body.winfo_height(), 1)
        self.assertLessEqual(
            side.body.winfo_height(),
            side.canvas.winfo_height(),
            "sidebar content should fit at the default window size without scrolling",
        )
        boxes = self._checkboxes()
        # 2 "All" boxes + the two "remembered" toggles + one per map/condition
        self.assertEqual(
            len(boxes),
            2 + 2 + len(self.app._map_vars) + len(self.app._cond_vars),
        )
        for box in boxes:
            x = box.winfo_rootx() + min(12, box.winfo_width() // 2)
            y = box.winfo_rooty() + box.winfo_height() // 2
            self.assertIs(
                self.app.winfo_containing(x, y),
                box,
                f"checkbox {box.cget('text')!r} is not clickable at the default window size",
            )

    def test_real_clicks_select_map_and_condition(self):
        maps, conds, others = self._checkbox_groups()
        self._click(others[str(self.app._all_maps_var)])
        self._click(maps["Pendola Pass"])
        self._click(others[str(self.app._all_conds_var)])
        self._click(conds["Ceasefire"])

        self.assertEqual(self.app._filters.maps, ("Pendola Pass",))
        self.assertEqual(self.app._filters.conditions, ("Ceasefire",))

        self.app._notebook.select(1)
        self.app.update()
        texts = self._texts(self.app._schedule_body)
        self.assertIn("2 matching occurrences", texts)
        self.assertIn("Ceasefire", texts)
        joined = " ".join(texts)
        self.assertIn("Pendola Pass ·", joined)
        self.assertNotIn("Snowblind", joined)
        self.assertIn("Maps: Pendola Pass", joined)
        self.assertIn("Conditions: Ceasefire", joined)

    def test_empty_state_explains_missing_condition_selection(self):
        _, _, others = self._checkbox_groups()
        self._click(others[str(self.app._all_conds_var)])
        self.app._notebook.select(1)
        self.app.update()
        self.assertEqual(self.app._filters.conditions, ())
        texts = self._texts(self.app._schedule_body)
        self.assertIn(
            "No conditions selected — tick at least one condition under CONDITIONS.",
            texts,
        )
        self.assertIn("Conditions: none", " ".join(texts))

        self.app._notebook.select(0)
        self.app.update()
        live_texts = " ".join(self._texts(self.app._live_body))
        self.assertIn("No conditions selected", live_texts)
        self.assertNotIn("Nothing active right now", live_texts)

    def test_empty_state_explains_time_window_and_show_all_button(self):
        self.app._set_filters(
            maps=("Pendola Pass",), conditions=("Ceasefire",), window="6h"
        )
        self.app._notebook.select(1)
        self.app.update()
        joined = " ".join(self._texts(self.app._schedule_body))
        self.assertIn("2 occurrences match your other filters", joined)
        self.assertIn("fall outside the “Next 6 h” time window", joined)

        buttons = [
            button
            for button in self._buttons(self.app._schedule_body)
            if button.cget("text") == "Show all upcoming"
        ]
        self.assertEqual(len(buttons), 1)
        buttons[0].invoke()
        self.app.update()
        self.assertEqual(self.app._filters.window, "upcoming")
        texts = self._texts(self.app._schedule_body)
        self.assertIn("2 matching occurrences", texts)
        self.assertIn("Ceasefire", texts)

    def test_notes_and_stars_are_per_occurrence(self):
        ceasefires = sorted(
            (occ for occ in self.app._occurrences if occ.condition_name == "Ceasefire"),
            key=core.sort_key,
        )
        self.assertEqual(len(ceasefires), 2)
        first, second = ceasefires
        self.assertEqual(first.pair_key, second.pair_key)
        self.assertNotEqual(first.key, second.key)

        self.app.toggle_favorite(first.key)
        self.app._save_note(first.key, "first slot only")
        self.app.update()
        self.assertEqual(self.app._favorites, {first.key})
        self.assertEqual(self.app._notes, {first.key: "first slot only"})

        # the note and star only appear on that one occurrence card
        self.app._notebook.select(1)
        self.app.update()
        texts = self._texts(self.app._schedule_body)
        self.assertEqual(sum(1 for t in texts if "first slot only" in t), 1)
        starred_buttons = [
            button
            for button in self._buttons(self.app._schedule_body)
            if button.cget("text") == "★ Saved"
        ]
        self.assertEqual(len(starred_buttons), 1)

        # only-starred keeps just that slot
        self.app._starred_only_var.set(True)
        self.app._on_filter_widget_changed()
        self.app.update()
        texts = self._texts(self.app._schedule_body)
        self.assertIn("1 matching occurrence", texts)
        self.assertIn("Ceasefire", texts)
        self.assertEqual(sum(1 for t in texts if "starts in" in t), 1)
        self.app._reset_filters()
        self.app.update()

        # the Saved tab lists the exact day/time slot with its own note
        self.app._notebook.select(2)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn("SAVED SLOTS & NOTES", saved)
        self.assertIn("first slot only", saved)
        self.assertIn("Ceasefire", saved)
        self.assertIn(core.format_time_range(first.start, first.end), saved)
        self.assertNotIn(core.format_time_range(second.start, second.end), saved)
        self.assertIn("1 saved slot · 1 with notes", self.app._saved_count_var.get())

    def test_notes_and_stars_are_per_occurrence_dialog_targets_slot(self):
        occurrence = next(
            occ for occ in self.app._occurrences if occ.condition_name == "Ceasefire"
        )
        self.app._save_note(occurrence.key, "dialog slot note")
        self.app.update()
        self.app.open_note_dialog(occurrence.key)
        self.app.update()
        dialogs = [w for w in self.app.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(len(dialogs), 1)
        dialog = dialogs[0]
        self.assertIn("Ceasefire", dialog.title() + " ".join(self._texts(dialog)))
        self.assertIn(core.format_time_range(occurrence.start, occurrence.end), " ".join(self._texts(dialog)))
        dialog._cancel()
        self.app.update()

    def test_live_next_line_marks_items_outside_the_window(self):
        self.app._window_var.set("6h")
        self.app._on_filter_widget_changed()
        self.app.update()
        self.app._notebook.select(0)
        self.app.update()
        live_texts = " ".join(self._texts(self.app._live_body))
        self.assertIn("outside the “Next 6 h” window", live_texts)
        self.assertIn("Snowblind", live_texts)

        self.app._window_var.set("upcoming")
        self.app._on_filter_widget_changed()
        self.app.update()
        live_texts = " ".join(self._texts(self.app._live_body))
        self.assertNotIn("outside the", live_texts)


if __name__ == "__main__":
    unittest.main()

