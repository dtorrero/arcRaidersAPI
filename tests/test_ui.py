"""UI tests that need a display; skipped automatically when Tk cannot open one."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import tkinter as tk
from tkinter import ttk

from arc_conditions import core, store, trial_images, ui, updates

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
        self._old_env = {
            key: os.environ.get(key)
            for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA")
        }
        os.environ["XDG_CONFIG_HOME"] = self._config.name
        os.environ["XDG_CACHE_HOME"] = self._config.name
        os.environ["APPDATA"] = self._config.name
        os.environ["LOCALAPPDATA"] = self._config.name
        self.addCleanup(self._restore_env)
        self.moment = datetime.now(UTC)
        self.payload = self._make_payload()
        self.trials_payload = self._make_trials_payload()
        self.app = ui.App(
            fetcher=lambda **kwargs: self.payload,
            trials_fetcher=lambda **kwargs: self.trials_payload,
            autostart=False,
        )
        self.addCleanup(self._destroy_app)
        self.app._on_fetch_done(self.payload, None, self.trials_payload, None)
        self.app.update()
        self.app.update_idletasks()
        # The Windows build clamps the startup window to small screens; tests
        # assume the standard 1300x900 layout, so force it when clamped.
        if self.app.winfo_width() < 1300 or self.app.winfo_height() < 900:
            self.app.geometry("1300x900")
            self.app.update()

    def _restore_env(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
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
            kind: str,
            condition: str,
            map_name: str,
            start: timedelta,
            end: timedelta,
            region: str = "europe",
        ) -> dict:
            return {
                "type": kind,
                "conditionName": condition,
                "mapDisplayName": map_name,
                "regions": {region: {"start": iso(start), "end": iso(end)}},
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
                # North America has its own windows, so region switches have data
                entry(
                    "minor", "Bird City", "Buried City", 3 * hours, 4 * hours, "north-america"
                ),
                entry(
                    "major", "Snowblind", "Stella Montis", -minutes, 2 * minutes, "north-america"
                ),
            ]
        }

    def _make_trials_payload(self) -> dict:
        def trial(trial_id, name, kind="Damage", mult=5, maps=None, window_id=388774158):
            return {
                "id": f"weekly-trial:{trial_id}:1:{window_id}",
                "trial_id": trial_id,
                "name": name,
                "image_url": f"https://static.example/{trial_id}.webp",
                "guide_link": f"https://metaforge.app/arc-raiders/{trial_id}",
                "type": kind,
                "multiplier": mult,
                "milestones": [1000, 2000, 3000],
                "map_names": maps or [],
            }

        active = [
            trial("hairpin", "Damage ARC using Hairpin", maps=["Spaceport"]),
            trial("bastion", "Ride a Bastion", kind="DamageWhileStandingOnArc", mult=3),
        ]
        upcoming = [trial("anvil", "Damage ARC using Anvil", mult=2, window_id=939258325)]
        data = [
            {**item, "is_active": True, "upcoming": False, "window_id": 388774158}
            for item in active
        ] + [
            {**item, "is_active": False, "upcoming": True, "window_id": 939258325}
            for item in upcoming
        ]
        return {
            "activeWindowEnd": 1797933600,
            "nextWindowStart": 1797940800,
            "currentSeason": 6,
            "weeks": [
                {
                    "window_id": 388774158,
                    "season": 6,
                    "week": 11,
                    "start": 1797336000,
                    "end": 1797933600,
                    "state": "active",
                    "trials": active,
                },
                {
                    "window_id": 939258325,
                    "season": 6,
                    "week": 12,
                    "start": 1797940800,
                    "end": 1798538400,
                    "state": "upcoming",
                    "trials": upcoming,
                },
            ],
            "data": data,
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

    @staticmethod
    def _pump(widget: tk.Misc, seconds: float) -> None:
        """Run the event loop for ``seconds`` so delayed ``after`` jobs fire."""
        deadline = time.time() + seconds
        while time.time() < deadline:
            widget.update()
            time.sleep(0.01)

    def _write_trial_images(self, payload: dict, directory: Path) -> None:
        from PIL import Image, ImageDraw

        for trial in payload["weeks"][0]["trials"]:
            target = trial_images.cache_file(trial["image_url"], directory)
            target.parent.mkdir(parents=True, exist_ok=True)
            # Mimic the real MetaForge template: transparent 439×670 canvas
            # with the opaque card artwork (400×586) inset at (20, 42).
            image = Image.new("RGBA", (439, 670), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.rectangle((20, 42, 419, 627), fill=(40, 42, 48, 255))
            draw.rounded_rectangle(
                (212, 518, 227, 544),
                radius=7,
                outline=(250, 242, 228, 255),
                width=3,
            )
            image.save(target, format="PNG")

    # ------------------------------------------------------------- tests

    def test_tk_appname_is_unique(self):
        # Tk appends " #N" when another instance already owns the name on this display.
        self.assertTrue(
            str(self.app.tk.call("tk", "appname")).startswith("arcraiders-conditions")
        )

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
        self.assertIn('"Arcraiders-conditions"', props)
        self.assertIn('"arcraiders-conditions', props)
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

    def _dialogs(self) -> list[tk.Toplevel]:
        return [w for w in self.app.winfo_children() if isinstance(w, tk.Toplevel)]

    def _live_occurrence(self) -> core.Occurrence:
        now = self.app._now()
        return next(o for o in self.app._occurrences if o.status(now) == "live")

    def test_trials_tab_lists_current_week_and_switches_week(self):
        self.app._notebook.select(3)
        self.app.update()
        self.assertEqual(self.app._current_tab, "trials")
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("WEEKLY TRIALS", joined)
        self.assertIn("MetaForge", joined)
        self.assertIn("Damage ARC using Hairpin", joined)
        self.assertIn("Ride a Bastion", joined)
        self.assertIn("2 trials", joined)
        self.assertNotIn("Damage ARC using Anvil", joined)
        labels = [self.app._week_label(w, self.app._now()) for w in self.app._trial_weeks]
        self.assertEqual(len(labels), 2)
        self.assertEqual(self.app._trial_week_var.get(), labels[0])
        self.assertIn("this week", labels[0])
        self.app._trial_week_var.set(labels[1])
        self.app._on_trial_week_selected()
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Damage ARC using Anvil", joined)
        self.assertNotIn("Damage ARC using Hairpin", joined)

    def test_attach_event_to_trial_from_trials_tab(self):
        now = self.app._now()
        target = core.apply_filters(self.app._occurrences, core.Filters(), now)[0]
        trial = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        self.app._notebook.select(3)
        self.app.update()
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertIn(target.key, dialog._vars)
        dialog._vars[target.key].set(True)
        dialog._apply()
        self.app.update()
        self.assertEqual(self._dialogs(), [])
        self.assertEqual(self.app._trial_links[trial.id]["events"], [target.key])
        self.assertEqual(self.app._trial_links[trial.id]["name"], "Damage ARC using Hairpin")
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn(target.map_name, joined)
        self.assertIn(target.condition_name, joined)
        state = store.load_state()
        self.assertIn(trial.id, state["trial_links"])
        self.app._notebook.select(1)
        self.app.update()
        schedule_texts = " ".join(self._texts(self.app._schedule_body))
        self.assertIn("⚑ Damage ARC using Hairpin", schedule_texts)
        self.app.detach_trial_event(trial.id, target.key)
        self.app.update()
        self.assertNotIn(trial.id, self.app._trial_links)
        schedule_texts = " ".join(self._texts(self.app._schedule_body))
        self.assertNotIn("⚑ Damage ARC using Hairpin", schedule_texts)

    def test_event_card_trial_dialog_toggles_links(self):
        occurrence = self._live_occurrence()
        hairpin = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        anvil = self.app._trials_feed.upcoming[0]
        self.app.open_trial_link_dialog(occurrence.key)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertIn(hairpin.id, dialog._vars)
        self.assertIn(anvil.id, dialog._vars)
        dialog._vars[hairpin.id].set(True)
        dialog._apply()
        self.app.update()
        self.assertEqual(self._dialogs(), [])
        self.assertEqual(
            core.occurrence_trial_ids(self.app._trial_links, occurrence.key), [hairpin.id]
        )
        self.app._notebook.select(0)
        self.app.update()
        live_texts = self._texts(self.app._live_body)
        self.assertIn("⚑ Damage ARC using Hairpin", live_texts)
        self.assertIn("⚑ Trials…", live_texts)
        self.app.open_trial_link_dialog(occurrence.key)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertTrue(dialog._vars[hairpin.id].get())
        dialog._vars[hairpin.id].set(False)
        dialog._apply()
        self.app.update()
        self.assertEqual(core.occurrence_trial_ids(self.app._trial_links, occurrence.key), [])
        self.assertNotIn(hairpin.id, self.app._trial_links)

    def test_trial_links_with_unknown_trials_use_saved_snapshot(self):
        occurrence = self._live_occurrence()
        self.app._save_trial_links(
            {
                "weekly-trial:old:1:111": {
                    "name": "Old Week Trial",
                    "image_url": "",
                    "events": [occurrence.key],
                },
                "weekly-trial:gone:2:222": {
                    "name": "Vanished Trial",
                    "image_url": "",
                    "events": [occurrence.key],
                },
            }
        )
        self.app.update()
        self.app._notebook.select(3)
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("PLANNED FROM EARLIER WEEKS", joined)
        self.assertIn("Old Week Trial", joined)
        self.assertIn("Vanished Trial", joined)
        self.app._notebook.select(1)
        self.app.update()
        schedule_texts = " ".join(self._texts(self.app._schedule_body))
        self.assertIn("⚑ Old Week Trial", schedule_texts)
        self.assertIn("⚑ Vanished Trial", schedule_texts)

    def test_clear_ended_trial_events_button(self):
        hairpin = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        now = self.app._now()
        upcoming = core.apply_filters(self.app._occurrences, core.Filters(), now)
        ended = [occ for occ in self.app._occurrences if occ.end <= now]
        self.assertTrue(ended, "fixture should include an ended occurrence")
        keep_key = upcoming[0].key
        missing_key = "Spaceport::Ceasefire::2026-12-16T01:00:00Z"
        links = core.link_trial_event({}, hairpin, keep_key)
        links = core.link_trial_event(links, hairpin, ended[0].key)
        links = core.link_trial_event(links, hairpin, missing_key)
        self.app._save_trial_links(links)
        self.app._notebook.select(3)
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Clear ended events (2)", joined)

        with mock.patch.object(ui.messagebox, "askyesno", return_value=False) as ask:
            self.assertEqual(self.app.clear_ended_trial_events(), 0)
            ask.assert_called_once()
        self.assertEqual(len(core.trial_events(self.app._trial_links, hairpin.id)), 3)

        removed = self.app.clear_ended_trial_events(confirm=False)
        self.assertEqual(removed, 2)
        self.assertEqual(core.trial_events(self.app._trial_links, hairpin.id), [keep_key])
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertNotIn("Clear ended events", joined)
        state = store.load_state()
        self.assertEqual(state["trial_links"][hairpin.id]["events"], [keep_key])

    def test_clear_all_events_button_clears_only_that_trial(self):
        hairpin = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        bastion = next(t for t in self.app._trials_feed.active if t.trial_id == "bastion")
        now = self.app._now()
        upcoming = core.apply_filters(self.app._occurrences, core.Filters(), now)
        self.assertGreaterEqual(len(upcoming), 2)
        first_key = upcoming[0].key
        second_key = upcoming[1].key
        missing_key = "Spaceport::Ceasefire::2026-12-16T01:00:00Z"
        links = core.link_trial_event({}, hairpin, first_key)
        links = core.link_trial_event(links, hairpin, second_key)
        links = core.link_trial_event(links, hairpin, missing_key)
        links = core.link_trial_event(links, bastion, first_key)
        self.app._save_trial_links(links)
        self.app._notebook.select(3)
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("PLANNED EVENTS (3)", joined)
        self.assertIn("PLANNED EVENTS (1)", joined)
        clear_buttons = [
            button
            for button in self._buttons(self.app._trials_body)
            if button.cget("text") == "Clear all events"
        ]
        self.assertEqual(len(clear_buttons), 2)

        with mock.patch.object(ui.messagebox, "askyesno", return_value=False) as ask:
            self.assertEqual(self.app.clear_trial_events(hairpin.id), 0)
            ask.assert_called_once()
        self.assertEqual(
            set(core.trial_events(self.app._trial_links, hairpin.id)),
            {first_key, second_key, missing_key},
        )

        with mock.patch.object(ui.messagebox, "askyesno", return_value=True):
            clear_buttons[0].invoke()
        self.app.update()
        self.assertEqual(core.trial_events(self.app._trial_links, hairpin.id), [])
        self.assertEqual(core.trial_events(self.app._trial_links, bastion.id), [first_key])
        state = store.load_state()
        self.assertNotIn(hairpin.id, state["trial_links"])
        self.assertEqual(state["trial_links"][bastion.id]["events"], [first_key])
        remaining = [
            button
            for button in self._buttons(self.app._trials_body)
            if button.cget("text") == "Clear all events"
        ]
        self.assertEqual(len(remaining), 1)
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("No events planned yet", joined)
        self.assertNotIn("PLANNED EVENTS (3)", joined)

        self.assertEqual(self.app.clear_trial_events(bastion.id, confirm=False), 1)
        self.assertEqual(self.app.clear_trial_events(bastion.id, confirm=False), 0)

    def test_event_picker_select_all_respects_the_search(self):
        trial = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        now = self.app._now()
        upcoming = core.apply_filters(self.app._occurrences, core.Filters(), now)
        ceasefire = [o.key for o in upcoming if o.condition_name == "Ceasefire"]
        self.assertEqual(len(ceasefire), 2)
        all_keys = [o.key for o in upcoming]

        self.app._notebook.select(3)
        self.app.update()
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertIsNotNone(dialog._select_all_button)
        self.assertEqual(dialog._visible_keys, all_keys)
        self.assertEqual(
            dialog._select_all_button.cget("text"),
            f"Select all shown ({len(all_keys)})",
        )
        self.assertFalse(dialog._select_all_var.get())

        # search narrows the list; select-all only ticks the visible (matching) rows
        dialog._search_var.set("ceasefire")
        dialog._apply_search()
        self.assertEqual(dialog._visible_keys, ceasefire)
        self.assertEqual(dialog._select_all_button.cget("text"), "Select all shown (2)")
        dialog._select_all_var.set(True)
        dialog._on_select_all_toggled()
        self.assertTrue(all(dialog._vars[key].get() for key in ceasefire))
        others = [key for key in all_keys if key not in ceasefire]
        self.assertFalse(any(dialog._vars[key].get() for key in others))
        dialog._apply()
        self.app.update()
        self.assertEqual(core.trial_events(self.app._trial_links, trial.id), ceasefire)

        # reopen with the filter: the box reflects the two matches, individual
        # clicks re-sync it, and unticking it clears only the visible matches
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        dialog._search_var.set("ceasefire")
        dialog._apply_search()
        self.assertTrue(dialog._select_all_var.get())
        dialog._vars[ceasefire[0]].set(False)
        self.assertFalse(dialog._select_all_var.get())
        dialog._vars[ceasefire[0]].set(True)
        self.assertTrue(dialog._select_all_var.get())
        dialog._select_all_var.set(False)
        dialog._on_select_all_toggled()
        self.assertFalse(any(dialog._vars[key].get() for key in ceasefire))
        dialog._cancel()
        self.app.update()
        self.assertEqual(core.trial_events(self.app._trial_links, trial.id), ceasefire)

        # no search: select all ticks every upcoming/live slot at once
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        dialog._select_all_var.set(True)
        dialog._on_select_all_toggled()
        self.assertTrue(all(dialog._vars[key].get() for key in all_keys))
        dialog._apply()
        self.app.update()
        self.assertEqual(
            core.trial_events(self.app._trial_links, trial.id),
            core.sort_occurrence_keys(all_keys),
        )

    @staticmethod
    def _descendants(widget: tk.Misc) -> list[tk.Misc]:
        found: list[tk.Misc] = []
        for child in widget.winfo_children():
            found.append(child)
            found.extend(UiTests._descendants(child))
        return found

    def test_trial_points_set_display_dialog_and_clear(self):
        trial = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        self.app._notebook.select(3)
        self.app.update()
        self.assertEqual(self.app._current_tab, "trials")
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Set points…", joined)
        self.assertNotIn("1,500 pts", joined)

        self.app.set_trial_points(trial.id, 1500)
        self.app.update()
        texts = self._texts(self.app._trials_body)
        joined = " ".join(texts)
        self.assertIn("1,500 pts", joined)
        self.assertIn("1,000 ✓", joined)
        self.assertIn("next goal 2,000 (500 to go)", joined)
        self.assertIn("Points: 1,500", joined)
        bars = [w for w in self._descendants(self.app._trials_body) if isinstance(w, ttk.Progressbar)]
        self.assertGreaterEqual(len(bars), 1)
        self.assertEqual(store.load_state()["trial_points"], {trial.id: 1500})

        self.app.set_trial_points(trial.id, 3400)
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("3,400 pts", joined)
        self.assertIn("all goals reached ✓ (1,000 / 2,000 / 3,000)", joined)

        # dialog: prefilled, rejects bad input, saves a valid value
        self.app.open_points_dialog(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertEqual(dialog._entry_var.get(), "3400")
        dialog._entry_var.set("abc")
        dialog._save()
        self.app.update()
        self.assertEqual(self._dialogs(), [dialog])
        self.assertIn("whole number", dialog._error_var.get())
        self.assertEqual(self.app._trial_points[trial.id], 3400)
        dialog._entry_var.set("1,750")
        dialog._save()
        self.app.update()
        self.assertEqual(self._dialogs(), [])
        self.assertEqual(self.app._trial_points[trial.id], 1750)
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("1,750 pts", joined)
        self.assertIn("Points: 1,750", joined)

        # Clear removes the stored score and the progress row
        self.app.open_points_dialog(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        dialog._clear()
        self.app.update()
        self.assertNotIn(trial.id, self.app._trial_points)
        self.assertNotIn(trial.id, store.load_state()["trial_points"])
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Set points…", joined)
        self.assertNotIn("1,750 pts", joined)

    def test_trial_points_dialog_cancel_keeps_value(self):
        trial = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        self.app.set_trial_points(trial.id, 500)
        self.app.open_points_dialog(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        dialog._entry_var.set("9999")
        dialog._cancel()
        self.app.update()
        self.assertEqual(self._dialogs(), [])
        self.assertEqual(self.app._trial_points[trial.id], 500)

    def test_trial_points_shown_on_archived_trial_cards(self):
        occurrence = self._live_occurrence()
        archived_id = "weekly-trial:old:1:111"
        self.app._save_trial_links(
            {
                archived_id: {
                    "name": "Old Week Trial",
                    "image_url": "",
                    "events": [occurrence.key],
                }
            }
        )
        self.app.set_trial_points(archived_id, 1200)
        self.app.update()
        self.app._notebook.select(3)
        self.app.update()
        joined = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Old Week Trial", joined)
        self.assertIn("1,200 pts", joined)
        self.assertIn("Points: 1,200", joined)

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_photo_cache_get_scored_renders_and_caches(self):
        from PIL import Image, ImageDraw

        directory = Path(self._config.name)
        url = "https://static.example/scored.webp"
        target = trial_images.cache_file(url, directory)
        target.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (439, 670), (40, 42, 48))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (212, 518, 227, 544), radius=7, outline=(250, 242, 228), width=3
        )
        image.save(target, format="PNG")
        cache = trial_images.PhotoCache(directory)
        photo = cache.get_scored(url, (190, 290), 1750)
        self.assertIsNotNone(photo)
        self.assertLessEqual(photo.width(), 190)
        self.assertLessEqual(photo.height(), 290)
        self.assertIs(cache.get_scored(url, (190, 290), 1750), photo)
        other = cache.get_scored(url, (190, 290), 2000)
        self.assertIsNotNone(other)
        self.assertIsNot(other, photo)
        missing = cache.get_scored(
            "https://static.example/missing.webp", (190, 290), 1750
        )
        self.assertIsNone(missing)

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_fit_artwork_rgba_keeps_transparency_and_scales_to_box(self):
        from PIL import Image

        image = Image.new("RGBA", (439, 670), (0, 0, 255, 0))
        image.paste(Image.new("RGBA", (400, 586), (240, 200, 120, 255)), (20, 42))
        fitted = trial_images.fit_artwork_rgba(image, (146, 214))
        self.assertEqual(fitted.mode, "RGBA")
        self.assertEqual(fitted.size, (146, 214))
        self.assertEqual(fitted.getchannel("A").getbbox(), (0, 0, 146, 214))
        corner = fitted.getpixel((0, 0))
        self.assertEqual(corner[3], 255)
        # Premultiplied scaling keeps the card colour, not the hidden blue RGB.
        self.assertGreater(corner[0], 180)
        self.assertGreater(corner[2], 80)

    def test_summary_tab_shows_totals_progress_and_events(self):
        hairpin = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        bastion = next(t for t in self.app._trials_feed.active if t.trial_id == "bastion")
        occurrence = self._live_occurrence()
        self.app._apply_trial_events(hairpin, {occurrence.key})
        self.app.set_trial_points(hairpin.id, 1500)
        self.app.set_trial_points(bastion.id, 3200)
        self.app._notebook.select(4)
        self.app.update()
        self.assertEqual(self.app._current_tab, "summary")
        joined = " ".join(self._texts(self.app._summary_body))
        self.assertIn("THIS WEEK'S SUMMARY", joined)
        self.assertIn("MetaForge", joined)
        self.assertIn("4,700 pts total", joined)
        self.assertIn("4 of 6 goals reached", joined)
        self.assertIn("Damage ARC using Hairpin", joined)
        self.assertIn("Ride a Bastion", joined)
        self.assertIn("Damage While Standing On Arc · ×3", joined)
        self.assertIn("1,500 pts · next goal 2,000 (500 to go)", joined)
        self.assertIn("3,200 pts · all goals ✓", joined)
        self.assertIn("1 event planned", joined)
        self.assertIn("No events planned", joined)
        self.assertIn("Points: 1,500", joined)
        self.assertIn("Points: 3,200", joined)

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_summary_image_click_opens_points_dialog(self):
        from PIL import Image, ImageDraw

        hairpin = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        directory = Path(self._config.name) / "trial-images"
        target = trial_images.cache_file(hairpin.image_url, directory)
        target.parent.mkdir(parents=True, exist_ok=True)
        image = Image.new("RGB", (439, 670), (40, 42, 48))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (212, 518, 227, 544), radius=7, outline=(250, 242, 228), width=3
        )
        image.save(target, format="PNG")
        self.app._photo_cache = trial_images.PhotoCache(directory)
        self.app.set_trial_points(hairpin.id, 1750)
        self.app._notebook.select(4)
        self.app.update()
        label = self.app._summary_image_labels.get(hairpin.id)
        self.assertIsNotNone(label)
        self.assertEqual(str(label.cget("cursor")), "hand2")
        label.event_generate("<Button-1>", x=10, y=10)
        self.app.update()
        dialogs = self._dialogs()
        self.assertEqual(len(dialogs), 1)
        dialog = dialogs[0]
        self.assertEqual(dialog._entry_var.get(), "1750")
        dialog._cancel()
        self.app.update()
        self.assertEqual(self._dialogs(), [])

    def test_summary_passes_earned_stars_to_scored_artwork(self):
        hairpin = next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")
        bastion = next(t for t in self.app._trials_feed.active if t.trial_id == "bastion")
        self.app.set_trial_points(hairpin.id, 1500)
        self.app.set_trial_points(bastion.id, 3200)
        calls: dict[str, tuple[int, int]] = {}

        def fake_get_scored(url, size, points, stars=0):
            calls[url] = (points, stars)
            return None

        cache = mock.Mock()
        cache.get_scored.side_effect = fake_get_scored
        self.app._photo_cache = cache
        self.app._notebook.select(4)
        self.app.update()
        self.assertEqual(calls[hairpin.image_url], (1500, 1))
        self.assertEqual(calls[bastion.image_url], (3200, 3))

    def test_summary_image_size_clamps_to_row_width(self):
        size = ui.App._summary_image_size
        self.assertEqual(size(910, 5), (150, 220))
        self.assertEqual(size(620, 5), (92, 135))
        self.assertEqual(size(1550, 5), (220, 322))
        self.assertEqual(size(910, 2), (220, 322))
        self.assertEqual(size(100, 5), (84, 123))

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_summary_trial_cards_sit_in_one_horizontal_row(self):
        payload = self._make_trials_payload()
        active = payload["weeks"][0]["trials"]
        base = dict(active[0])
        for suffix in ("third", "fourth", "fifth"):
            clone = dict(base)
            clone["trial_id"] = f"{base['trial_id']}-{suffix}"
            clone["id"] = f"weekly-trial:{clone['trial_id']}:1:388774158"
            clone["name"] = f"Extra trial {suffix}"
            clone["image_url"] = f"https://static.example/{suffix}.webp"
            active.append(clone)
        directory = Path(self._config.name) / "trial-images"
        self._write_trial_images(payload, directory)
        self.app._photo_cache = trial_images.PhotoCache(directory)
        self.app._on_fetch_done(self.payload, None, payload, None)
        self.app.update()
        trials = self.app._summary_trials(self.app._trials_feed)
        self.assertEqual(len(trials), 5)
        self.app.set_trial_points(trials[0].id, 1750)
        self.app._notebook.select(4)
        self._pump(self.app, 0.4)
        self.assertEqual(self.app._current_tab, "summary")

        def assert_single_row() -> int:
            cards = self.app._summary_grid.winfo_children()
            self.assertEqual(len(cards), 5)
            infos = [card.grid_info() for card in cards]
            self.assertEqual({int(info["row"]) for info in infos}, {0})
            self.assertEqual([int(info["column"]) for info in infos], [0, 1, 2, 3, 4])
            # All card rectangles share one height and their buttons line up.
            heights = {card.winfo_height() for card in cards}
            self.assertEqual(len(heights), 1)
            self.assertGreater(heights.pop(), 0)
            button_rows = set()
            for card in cards:
                buttons = self._buttons(card)
                self.assertEqual(len(buttons), 1)
                button_rows.add((buttons[0].winfo_rooty(), buttons[0].winfo_height()))
            self.assertEqual(len(button_rows), 1)
            labels = [self.app._summary_image_labels[t.id] for t in trials]
            self.assertTrue(all(label is not None for label in labels))
            self.assertEqual(len({label.winfo_rooty() for label in labels}), 1)
            lefts = [label.winfo_rootx() for label in labels]
            self.assertEqual(lefts, sorted(lefts))
            self.assertEqual(len(set(lefts)), 5)
            widths = set()
            for label in labels:
                image_name = label.cget("image")
                if isinstance(image_name, (tuple, list)):
                    image_name = image_name[0]
                image_name = str(image_name)
                width = int(label.tk.call("image", "width", image_name))
                height = int(label.tk.call("image", "height", image_name))
                widths.add((width, height))
            self.assertEqual(len(widths), 1)
            expected_width, expected_height = ui.App._summary_image_size(
                self.app._summary_rendered_width, 5
            )
            self.assertEqual(widths.pop(), (expected_width, expected_height))
            return expected_width

        first_width = assert_single_row()
        first_available = self.app._summary_rendered_width
        # Smaller than any CI desktop (Windows runners clamp windows to their
        # 1024x768 screen, so resizing to 1024 would keep the same width).
        self.app.geometry("900x700")
        self._pump(self.app, 0.6)
        self.assertLess(self.app._summary_rendered_width, first_available)
        second_width = assert_single_row()
        self.assertLess(second_width, first_width)

    def test_initial_window_geometry_fits_screen(self):
        geometry = ui.App._initial_window_geometry
        self.assertEqual(geometry(1920, 1080), (1300, 900, 1020, 640))
        self.assertEqual(geometry(1440, 900), (1300, 900, 1020, 640))
        self.assertEqual(geometry(1366, 768), (1300, 678, 1020, 640))
        self.assertEqual(geometry(1092, 614), (1032, 524, 1020, 524))
        self.assertEqual(geometry(800, 600), (740, 510, 740, 510))

    def test_update_banner_shows_for_newer_release_and_opens_download(self):
        info = updates.UpdateInfo(
            version="9.9.9",
            tag="v9.9.9",
            page_url="https://example.test/release",
            download_url="https://example.test/setup.exe",
        )
        self.app._maybe_show_update(info)
        self.app.update()
        banner = self.app._update_banner
        self.assertIsNotNone(banner)
        joined = " ".join(self._texts(banner))
        self.assertIn("Update available: v9.9.9", joined)
        download = [b for b in self._buttons(banner) if b.cget("text") == "Download"]
        self.assertEqual(len(download), 1)
        with mock.patch.object(ui.webbrowser, "open") as browser:
            download[0].invoke()
            browser.assert_called_once_with("https://example.test/setup.exe")

    def test_update_banner_ignores_same_older_or_missing_versions(self):
        same = updates.UpdateInfo(
            version=updates.current_version(), tag="", page_url="u", download_url=None
        )
        older = updates.UpdateInfo(
            version="0.1.0", tag="v0.1.0", page_url="u", download_url=None
        )
        self.app._maybe_show_update(same)
        self.app._maybe_show_update(older)
        self.app._maybe_show_update(None)
        self.assertIsNone(self.app._update_banner)

    def test_update_banner_dismiss_persists_skipped_version(self):
        info = updates.UpdateInfo(
            version="9.9.9", tag="v9.9.9", page_url="u", download_url=None
        )
        self.app._maybe_show_update(info)
        self.app.update()
        banner = self.app._update_banner
        self.assertIsNotNone(banner)
        dismiss = [b for b in self._buttons(banner) if b.cget("text") == "✕"]
        self.assertEqual(len(dismiss), 1)
        dismiss[0].invoke()
        self.app.update()
        self.assertIsNone(self.app._update_banner)
        self.assertEqual(store.load_state()["skipped_update"], "9.9.9")
        self.app._maybe_show_update(info)
        self.assertIsNone(self.app._update_banner)

    def test_update_check_runs_in_background_when_enabled(self):
        info = updates.UpdateInfo(
            version="9.9.9", tag="v9.9.9", page_url="u", download_url=None
        )
        with mock.patch.object(updates, "check_enabled", return_value=True), mock.patch.object(
            updates, "fetch_latest_release", return_value=info
        ):
            self.app._start_update_check()
            self._pump(self.app, 0.8)
        self.assertIsNotNone(self.app._update_banner)

    def test_summary_tab_error_state_when_feed_missing(self):
        def failing(**kwargs):
            raise RuntimeError("trials down")

        broken = ui.App(
            fetcher=lambda **kwargs: self.payload,
            trials_fetcher=failing,
            autostart=False,
        )
        self.addCleanup(broken.destroy)
        broken._on_fetch_done(self.payload, None, None, "trials down")
        broken.update()
        broken._notebook.select(4)
        broken.update()
        joined = " ".join(self._texts(broken._summary_body))
        self.assertIn("Could not load weekly trials", joined)
        self.assertIn("trials down", joined)

    def test_trials_tab_error_state_when_feed_missing(self):
        def failing(**kwargs):
            raise RuntimeError("trials down")

        broken = ui.App(
            fetcher=lambda **kwargs: self.payload,
            trials_fetcher=failing,
            autostart=False,
        )
        self.addCleanup(broken.destroy)
        broken._on_fetch_done(self.payload, None, None, "trials down")
        broken.update()
        broken._notebook.select(3)
        broken.update()
        joined = " ".join(self._texts(broken._trials_body))
        self.assertIn("Could not load weekly trials", joined)
        self.assertIn("trials down", joined)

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

    # ------------------------------------------- auto-refresh and scroll memory

    def test_auto_refresh_is_scheduled_for_the_next_hour(self):
        moment = datetime(2026, 12, 16, 13, 37, 12, tzinfo=UTC)
        with mock.patch.object(self.app, "_now", return_value=moment):
            self.app._on_fetch_done(self.payload, None, self.trials_payload, None)
        self.assertEqual(
            self.app._refresh_at,
            datetime(2026, 12, 16, 14, 0, 5, tzinfo=UTC),
        )
        self.assertRegex(self.app._status_var.get(), r"auto-refresh \d\d:\d\d")

    def test_failed_refresh_retries_before_the_next_hour(self):
        moment = datetime(2026, 12, 16, 13, 37, 12, tzinfo=UTC)
        with mock.patch.object(self.app, "_now", return_value=moment):
            self.app._on_fetch_done(None, "network down", None, None)
        self.assertEqual(
            self.app._refresh_at,
            datetime(2026, 12, 16, 13, 38, 12, tzinfo=UTC),
        )
        self.assertIn("retrying", self.app._status_var.get())

    def test_tick_refreshes_only_at_the_hour_boundary(self):
        self.app._refresh_at = datetime(2026, 12, 16, 14, 0, 5, tzinfo=UTC)
        with mock.patch.object(self.app, "refresh") as refresh, mock.patch.object(
            self.app, "_schedule_tick"
        ):
            with mock.patch.object(
                self.app,
                "_now",
                return_value=datetime(2026, 12, 16, 13, 59, 59, tzinfo=UTC),
            ):
                self.app._tick()
            refresh.assert_not_called()
            with mock.patch.object(
                self.app,
                "_now",
                return_value=datetime(2026, 12, 16, 14, 0, 6, tzinfo=UTC),
            ):
                self.app._tick()
            refresh.assert_called_once_with(force=True)

    def test_scroll_frame_keeps_offset_across_rebuild(self):
        window = tk.Toplevel(self.app)
        self.addCleanup(window.destroy)
        window.geometry("420x220+40+40")
        frame = ui.ScrollFrame(window, bg=ui.COLORS["bg"])
        frame.pack(fill="both", expand=True)

        def fill() -> None:
            for index in range(80):
                ttk.Label(frame.body, text=f"row {index}").pack(anchor="w")

        fill()
        window.update()
        frame.canvas.yview_moveto(0.5)
        window.update()
        offset = frame.scroll_offset()
        self.assertGreater(offset, 0)

        for child in frame.body.winfo_children():
            child.destroy()
        fill()
        frame.restore_offset(offset)
        window.update()
        self.assertAlmostEqual(frame.scroll_offset(), offset, delta=1)

    def _make_tall_payload(self) -> dict:
        def iso(delta: timedelta) -> str:
            return (self.moment + delta).strftime("%Y-%m-%dT%H:%M:%S.000Z")

        map_names = [
            "Spaceport",
            "Blue Gate",
            "Buried City",
            "Pendola Pass",
            "Stella Montis",
            "Dam Battlegrounds",
        ]
        condition_names = [
            "Snowblind",
            "Ceasefire",
            "Night Raid",
            "Bird City",
            "Lush Meadows",
        ]
        conditions = []
        for hour in range(1, 7):
            for index, map_name in enumerate(map_names):
                conditions.append(
                    {
                        "type": "major" if index % 2 else "minor",
                        "conditionName": condition_names[
                            (hour + index) % len(condition_names)
                        ],
                        "mapDisplayName": map_name,
                        "regions": {
                            "europe": {
                                "start": iso(timedelta(hours=hour)),
                                "end": iso(timedelta(hours=hour, minutes=59)),
                            }
                        },
                    }
                )
        return {"conditions": conditions}

    def test_refresh_keeps_schedule_scroll_position(self):
        payload = self._make_tall_payload()
        self.app.geometry("1020x640")
        self.app.update()
        self.app._notebook.select(1)
        self.app.update()
        self.app._on_fetch_done(payload, None, self.trials_payload, None)
        self.app.update()
        self.app.update_idletasks()
        scroll = self.app._schedule_scroll
        scroll.canvas.yview_moveto(0.5)
        self.app.update()
        before = scroll.scroll_offset()
        self.assertGreater(before, 0)

        self.app._on_fetch_done(payload, None, self.trials_payload, None)
        self.app.update()
        self.app.update_idletasks()
        self.assertAlmostEqual(scroll.scroll_offset(), before, delta=2)

    # --------------------------------------------------- saved slots and regions

    def _select_region(self, region: str) -> None:
        self.app._region_var.set(core.REGION_LABELS[region])
        self.app._on_region_selected()
        self.app.update()

    def _other_region(self) -> str:
        return "north-america" if self.app._region != "north-america" else "europe"

    def test_saved_slot_records_its_region_and_persists(self):
        occurrence = next(
            occ for occ in self.app._occurrences if occ.condition_name == "Ceasefire"
        )
        region = self.app._region
        self.app.toggle_favorite(occurrence.key)
        self.app.update()
        self.assertEqual(self.app._favorite_regions, {occurrence.key: region})
        self.assertEqual(self.app._state["favorite_regions"], {occurrence.key: region})

        reloaded = ui.App(
            fetcher=lambda **kwargs: self.payload,
            trials_fetcher=lambda **kwargs: self.trials_payload,
            autostart=False,
        )
        self.addCleanup(reloaded.destroy)
        self.assertEqual(reloaded._favorites, {occurrence.key})
        self.assertEqual(reloaded._favorite_regions, {occurrence.key: region})

        self.app.toggle_favorite(occurrence.key)
        self.app.update()
        self.assertEqual(self.app._favorite_regions, {})
        self.assertEqual(self.app._state["favorite_regions"], {})

    def test_saved_slot_from_another_region_shows_its_region(self):
        occurrence = next(
            occ for occ in self.app._occurrences if occ.condition_name == "Ceasefire"
        )
        origin = self.app._region
        label = core.REGION_LABELS[origin]
        self.app.toggle_favorite(occurrence.key)
        self.app.update()

        self._select_region(self._other_region())
        self.app._notebook.select(2)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn("Ceasefire", saved)
        self.assertIn(label, saved)
        self.assertNotIn("no longer in the current API window", saved)

        self._select_region(origin)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn(core.format_time_range(occurrence.start, occurrence.end), saved)
        self.assertIn(label, saved)

    def test_legacy_saved_slot_infers_its_region_from_the_feed(self):
        occurrence = next(
            occ for occ in self.app._occurrences if occ.condition_name == "Ceasefire"
        )
        label = core.REGION_LABELS[self.app._region]
        # An older version saved only the key, with no region recorded.
        self.app._favorites.add(occurrence.key)
        self.app._favorite_regions.pop(occurrence.key, None)
        self.app._state["favorites"] = sorted(self.app._favorites)
        self.app._state["favorite_regions"] = {}

        self._select_region(self._other_region())
        self.app._notebook.select(2)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn("Ceasefire", saved)
        self.assertIn(label, saved)
        self.assertNotIn("no longer in the current API window", saved)

    def test_saved_slot_expired_in_another_region_still_shows_its_region(self):
        now = self.app._now()
        origin = self.app._region
        label = core.REGION_LABELS[origin]
        gone = core.Occurrence(
            "Pendola Pass",
            "Night Raid",
            "major",
            origin,
            now - timedelta(hours=30),
            now - timedelta(hours=29),
        )
        self.app.toggle_favorite(gone.key)
        self.app.update()

        self._select_region(self._other_region())
        self.app._notebook.select(2)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn("Pendola Pass", saved)
        self.assertIn("local", saved)
        self.assertIn(label, saved)
        self.assertNotIn("no longer in the current API window", saved)

    def test_saved_slot_gone_from_its_region_shows_its_region(self):
        now = self.app._now()
        label = core.REGION_LABELS[self.app._region]
        gone = core.Occurrence(
            "Pendola Pass",
            "Night Raid",
            "major",
            self.app._region,
            now - timedelta(hours=30),
            now - timedelta(hours=29),
        )
        self.app.toggle_favorite(gone.key)
        self.app.update()
        self.app._notebook.select(2)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn("local", saved)
        self.assertIn(label, saved)
        self.assertNotIn("no longer in the current API window", saved)

    def test_legacy_saved_slot_without_region_or_feed_keeps_the_old_message(self):
        # A slot saved by an older version: no recorded region and not in any feed.
        key = core.occurrence_key(
            "Pendola Pass", "Night Raid", self.app._now() - timedelta(hours=30)
        )
        self.app._favorites.add(key)
        self.app._favorite_regions.pop(key, None)
        self.app._state["favorites"] = sorted(self.app._favorites)
        self.app._state["favorite_regions"] = {}
        self.app._notebook.select(2)
        self.app.update()
        saved = " ".join(self._texts(self.app._saved_body))
        self.assertIn("Pendola Pass", saved)
        self.assertIn("no longer in the current API window", saved)
        self.assertNotIn(core.REGION_LABELS[self.app._region], saved)

    def test_clear_saved_clears_favorite_regions(self):
        occurrence = next(occ for occ in self.app._occurrences)
        self.app.toggle_favorite(occurrence.key)
        with mock.patch.object(ui.messagebox, "askyesno", return_value=True):
            self.app._clear_saved()
        self.assertEqual(self.app._favorites, set())
        self.assertEqual(self.app._favorite_regions, {})
        self.assertEqual(self.app._state["favorite_regions"], {})

    # ------------------------------------------------- multi-region trial events

    def _upcoming_current(self, condition: str | None = None) -> core.Occurrence:
        now = self.app._now()
        return next(
            occ
            for occ in self.app._occurrences
            if occ.end > now and (condition is None or occ.condition_name == condition)
        )

    def _upcoming_other_region(self) -> core.Occurrence:
        now = self.app._now()
        return next(
            occ
            for occ in self.app._region_occurrences.get(self._other_region(), [])
            if occ.end > now
        )

    def _hairpin_trial(self) -> core.Trial:
        return next(t for t in self.app._trials_feed.active if t.trial_id == "hairpin")

    def test_trial_event_picker_has_a_checkbox_per_region(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        self.app._notebook.select(3)
        self.app.update()
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertEqual(set(dialog._group_vars), set(core.REGIONS))
        self.assertTrue(dialog._group_vars[self.app._region].get())
        for region in core.REGIONS:
            if region != self.app._region:
                self.assertFalse(dialog._group_vars[region].get())
        self.assertEqual(
            dialog._visible_keys,
            [occ.key for occ in self.app._occurrences if occ.end > now],
        )
        dialog._cancel()
        self.app.update()

    def test_trial_event_picker_attaches_events_from_multiple_regions(self):
        trial = self._hairpin_trial()
        europe = self._upcoming_current("Ceasefire")
        north_america = self._upcoming_other_region()
        self.app._notebook.select(3)
        self.app.update()
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertNotIn(north_america.key, dialog._visible_keys)
        self.assertIn(north_america.key, dialog._vars)

        dialog._group_vars[self._other_region()].set(True)
        dialog._on_group_toggled()
        self.assertIn(north_america.key, dialog._visible_keys)
        dialog._vars[europe.key].set(True)
        dialog._vars[north_america.key].set(True)
        dialog._apply()
        self.app.update()
        self.assertEqual(
            core.trial_events(self.app._trial_links, trial.id),
            core.sort_occurrence_keys([europe.key, north_america.key]),
        )
        trials_text = " ".join(self._texts(self.app._trials_body))
        # The running event is shown by default; the upcoming one is collapsed.
        self.assertIn(core.REGION_LABELS[self._other_region()], trials_text)
        self.assertIn("Show upcoming event (1)", trials_text)
        self.assertNotIn("Ceasefire", trials_text)
        self.app.toggle_trial_event_group(trial.id, "upcoming")
        self.app.update()
        trials_text = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Ceasefire", trials_text)
        self.assertIn(core.REGION_LABELS[self.app._region], trials_text)

    def test_trial_event_picker_keeps_links_from_hidden_regions(self):
        trial = self._hairpin_trial()
        current = self._upcoming_current("Ceasefire")
        other = self._upcoming_other_region()
        links = core.link_trial_event({}, trial, current.key)
        links = core.link_trial_event(links, trial, other.key)
        self.app._save_trial_links(links)
        self.app.update()
        self.app._notebook.select(3)
        self.app.update()
        self.app.open_trial_event_picker(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        other_region = self._other_region()
        self.assertFalse(dialog._group_vars[other_region].get())
        self.assertTrue(dialog._vars[other.key].get())
        self.assertNotIn(other.key, dialog._visible_keys)

        dialog._vars[current.key].set(False)
        dialog._apply()
        self.app.update()
        self.assertEqual(
            core.trial_events(self.app._trial_links, trial.id), [other.key]
        )

    def test_clear_ended_events_keeps_other_region_events(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        other = self._upcoming_other_region()
        ended = next(occ for occ in self.app._occurrences if occ.end <= now)
        links = core.link_trial_event({}, trial, other.key)
        links = core.link_trial_event(links, trial, ended.key)
        self.app._save_trial_links(links)
        self.app._notebook.select(3)
        self.app.update()
        trials_text = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Clear ended events (1)", trials_text)
        self.assertIn(core.REGION_LABELS[self._other_region()], trials_text)
        removed = self.app.clear_ended_trial_events(confirm=False)
        self.assertEqual(removed, 1)
        self.assertEqual(
            core.trial_events(self.app._trial_links, trial.id), [other.key]
        )

    # ------------------------------------------------- running trial events

    def _trial_labels(self) -> list[ttk.Label]:
        return [
            widget
            for widget in self._descendants(self.app._trials_body)
            if isinstance(widget, ttk.Label)
        ]

    def test_trial_events_running_now_are_highlighted(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        live = next(occ for occ in self.app._occurrences if occ.status(now) == "live")
        upcoming = self._upcoming_current("Snowblind")
        ended = next(occ for occ in self.app._occurrences if occ.end <= now)
        links: dict = {}
        for occurrence in (live, upcoming, ended):
            links = core.link_trial_event(links, trial, occurrence.key)
        self.app._save_trial_links(links)
        self.app._notebook.select(3)
        self.app.update()

        labels = self._trial_labels()
        live_badges = [
            label
            for label in labels
            if str(label.cget("style")) == "BadgeLive.TLabel"
            and str(label.cget("text")) == "LIVE"
        ]
        self.assertEqual(len(live_badges), 1)
        live_labels = [
            label for label in labels if str(label.cget("style")) == "CardLive.TLabel"
        ]
        self.assertEqual(len(live_labels), 1)
        live_text = str(live_labels[0].cget("text"))
        self.assertIn(live.map_name, live_text)
        self.assertIn("ends in", live_text)

        # Upcoming and past rows start collapsed behind their toggle buttons.
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Show upcoming event (1)", texts)
        self.assertIn("Show past event (1)", texts)
        self.assertNotIn(upcoming.map_name, texts)
        self.assertNotIn(ended.map_name, texts)

        self.app.toggle_trial_event_group(trial.id, "upcoming")
        self.app.toggle_trial_event_group(trial.id, "past")
        self.app.update()
        by_text = {
            str(label.cget("text")): str(label.cget("style"))
            for label in self._trial_labels()
        }
        upcoming_text = next(
            text for text in by_text if upcoming.map_name in text and "starts in" in text
        )
        self.assertEqual(by_text[upcoming_text], "Card.TLabel")
        ended_text = next(
            text for text in by_text if ended.map_name in text and "ended" in text
        )
        self.assertEqual(by_text[ended_text], "CardMuted.TLabel")

    def test_trial_event_live_badge_for_other_region_event(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        other_region = self._other_region()
        other_live = next(
            occ
            for occ in self.app._region_occurrences[other_region]
            if occ.status(now) == "live"
        )
        self.app._save_trial_links(core.link_trial_event({}, trial, other_live.key))
        self.app._notebook.select(3)
        self.app.update()

        labels = self._trial_labels()
        live_badges = [
            label
            for label in labels
            if str(label.cget("style")) == "BadgeLive.TLabel"
            and str(label.cget("text")) == "LIVE"
        ]
        self.assertEqual(len(live_badges), 1)
        live_labels = [
            label for label in labels if str(label.cget("style")) == "CardLive.TLabel"
        ]
        self.assertEqual(len(live_labels), 1)
        text = str(live_labels[0].cget("text"))
        self.assertIn(core.REGION_LABELS[other_region], text)
        self.assertIn("ends in", text)

    def test_status_snapshot_covers_all_regions(self):
        other_keys = {
            occ.key
            for region, occurrences in self.app._region_occurrences.items()
            for occ in occurrences
            if region != self.app._region
        }
        self.assertTrue(other_keys)
        snapshot = self.app._snapshot_statuses()
        self.assertEqual(set(snapshot), set(self.app._occurrence_index))
        self.assertTrue(other_keys <= set(snapshot))

    def test_trial_event_turns_live_on_tick(self):
        trial = self._hairpin_trial()
        upcoming = self._upcoming_current("Snowblind")
        self.app._save_trial_links(core.link_trial_event({}, trial, upcoming.key))
        self.app._notebook.select(3)
        self.app.update()
        self.assertFalse(
            any(
                str(label.cget("text")) == "LIVE"
                for label in self._trial_labels()
            )
        )

        later = upcoming.start + timedelta(minutes=5)
        with mock.patch.object(self.app, "refresh"), mock.patch.object(
            self.app, "_schedule_tick"
        ), mock.patch.object(self.app, "_now", return_value=later):
            self.app._tick()
            self.app.update()
        live_badges = [
            label
            for label in self._trial_labels()
            if str(label.cget("style")) == "BadgeLive.TLabel"
            and str(label.cget("text")) == "LIVE"
        ]
        self.assertEqual(len(live_badges), 1)

    def test_trial_events_default_to_live_only_with_group_buttons(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        live = next(occ for occ in self.app._occurrences if occ.status(now) == "live")
        upcoming = [
            occ
            for occ in self.app._occurrences
            if occ.status(now) == "upcoming" and occ.condition_name == "Ceasefire"
        ]
        self.assertEqual(len(upcoming), 2)
        ended = next(occ for occ in self.app._occurrences if occ.end <= now)
        missing_key = "Spaceport::Snowblind::2026-12-16T01:00:00Z"
        links: dict = {}
        for occurrence_key in (
            live.key,
            upcoming[0].key,
            upcoming[1].key,
            ended.key,
            missing_key,
        ):
            links = core.link_trial_event(links, trial, occurrence_key)
        self.app._save_trial_links(links)
        self.app._notebook.select(3)
        self.app.update()

        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn(live.condition_name, texts)
        self.assertNotIn("Ceasefire", texts)
        self.assertNotIn(ended.condition_name, texts)
        self.assertIn("Show upcoming events (2)", texts)
        self.assertIn("Show past events (2)", texts)

        show_upcoming = next(
            button
            for button in self._buttons(self.app._trials_body)
            if button.cget("text") == "▸ Show upcoming events (2)"
        )
        show_upcoming.invoke()
        self.app.update()
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Hide upcoming events (2)", texts)
        self.assertIn("Ceasefire", texts)
        self.assertNotIn(ended.condition_name, texts)

        show_past = next(
            button
            for button in self._buttons(self.app._trials_body)
            if button.cget("text") == "▸ Show past events (2)"
        )
        show_past.invoke()
        self.app.update()
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Hide past events (2)", texts)
        self.assertIn(ended.condition_name, texts)
        self.assertIn("not in the current API window", texts)

        hide_upcoming = next(
            button
            for button in self._buttons(self.app._trials_body)
            if button.cget("text") == "▾ Hide upcoming events (2)"
        )
        hide_upcoming.invoke()
        self.app.update()
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Show upcoming events (2)", texts)
        self.assertNotIn("Ceasefire", texts)

    def test_trial_event_group_state_survives_rerender(self):
        trial = self._hairpin_trial()
        upcoming = self._upcoming_current("Ceasefire")
        self.app._save_trial_links(core.link_trial_event({}, trial, upcoming.key))
        self.app._notebook.select(3)
        self.app.update()
        self.app.toggle_trial_event_group(trial.id, "upcoming")
        self.app.update()
        self.assertIn("Ceasefire", " ".join(self._texts(self.app._trials_body)))

        self.app._notebook.select(0)
        self.app.update()
        self.app._notebook.select(3)
        self.app.update()
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Ceasefire", texts)
        self.assertIn("Hide upcoming event (1)", texts)

    def test_trial_events_without_hidden_groups_have_no_toggle_buttons(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        live = next(occ for occ in self.app._occurrences if occ.status(now) == "live")
        self.app._save_trial_links(core.link_trial_event({}, trial, live.key))
        self.app._notebook.select(3)
        self.app.update()
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn(live.condition_name, texts)
        self.assertNotIn("Show upcoming", texts)
        self.assertNotIn("Show past", texts)

        upcoming = self._upcoming_current("Snowblind")
        self.app._save_trial_links(
            core.link_trial_event(self.app._trial_links, trial, upcoming.key)
        )
        self.app.update()
        texts = " ".join(self._texts(self.app._trials_body))
        self.assertIn("Show upcoming event (1)", texts)
        self.assertNotIn("Show past", texts)


    # -------------------------------------------------- trial condition rules

    def test_trial_rule_shows_trial_on_matching_schedule_cards(self):
        trial = self._hairpin_trial()
        target = self._upcoming_current()
        rule = {"map": target.map_name, "condition": target.condition_name}
        self.app.add_trial_rule(trial, rule)
        self.app.update()
        self.assertEqual(core.trial_rules(self.app._trial_links, trial.id), [rule])
        state = store.load_state()
        entry = state["trial_links"][trial.id]
        self.assertEqual(entry["trial_id"], "hairpin")
        self.assertEqual(entry["rules"], [rule])
        self.assertEqual(entry["events"], [])
        self.assertIn(trial.id, core.occurrence_trial_ids(self.app._trial_links, target.key))
        other = next(
            occ
            for occ in self.app._occurrences
            if occ.end > self.app._now()
            and (occ.map_name, occ.condition_name)
            != (target.map_name, target.condition_name)
        )
        self.assertNotIn(
            trial.id, core.occurrence_trial_ids(self.app._trial_links, other.key)
        )
        self.app._notebook.select(1)
        self.app.update()
        schedule_texts = self._texts(self.app._schedule_body)
        self.assertIn("⚑ Damage ARC using Hairpin", schedule_texts)
        self.assertIn("⚑ Trials…", schedule_texts)
        self.app._notebook.select(3)
        self.app.update()
        trials_text = " ".join(self._texts(self.app._trials_body))
        self.assertIn("CONDITION RULES (1)", trials_text)
        self.assertIn(f"{target.map_name} + {target.condition_name}", trials_text)
        self.assertIn("Matches", trials_text)

    def test_trial_rule_dialog_adds_and_removes_rules(self):
        trial = self._hairpin_trial()
        target = self._upcoming_current()
        self.app._notebook.select(3)
        self.app.update()
        self.app.open_trial_rule_dialog(trial)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertEqual(dialog._rules, [])
        expected_map = "Spaceport" if "Spaceport" in dialog._maps else dialog.ANY_MAP
        self.assertEqual(dialog._map_var.get(), expected_map)
        self.assertEqual(dialog._condition_var.get(), dialog.ANY_CONDITION)
        dialog._map_var.set(dialog.ANY_MAP)
        dialog._on_pick()
        self.assertTrue(dialog._add_button.instate(["disabled"]))
        self.assertIsNone(dialog.selected_rule())

        dialog._map_var.set(target.map_name)
        dialog._condition_var.set(target.condition_name)
        dialog._on_pick()
        self.assertTrue(dialog._add_button.instate(["!disabled"]))
        dialog._add()
        self.app.update()
        self.assertEqual(
            core.trial_rules(self.app._trial_links, trial.id),
            [{"map": target.map_name, "condition": target.condition_name}],
        )
        self.assertEqual(len(dialog._rules), 1)
        dialog._on_pick()
        self.assertTrue(dialog._add_button.instate(["disabled"]))
        self.assertIn(
            trial.id, core.occurrence_trial_ids(self.app._trial_links, target.key)
        )

        dialog._remove({"map": target.map_name, "condition": target.condition_name})
        self.app.update()
        self.assertEqual(core.trial_rules(self.app._trial_links, trial.id), [])
        self.assertNotIn(trial.id, self.app._trial_links)
        self.assertEqual(dialog._rules, [])
        dialog._close()
        self.app.update()
        self.assertEqual(self._dialogs(), [])


    def test_rule_only_trial_survives_event_cleanup(self):
        trial = self._hairpin_trial()
        now = self.app._now()
        live = next(occ for occ in self.app._occurrences if occ.status(now) == "live")
        ended = next(occ for occ in self.app._occurrences if occ.end <= now)
        links = core.link_trial_event({}, trial, ended.key)
        links = core.add_trial_rule(links, trial, {"map": live.map_name})
        self.app._save_trial_links(links)
        self.app._notebook.select(3)
        self.app.update()
        self.assertIn(
            "Clear ended events (1)", " ".join(self._texts(self.app._trials_body))
        )
        self.assertEqual(self.app.clear_ended_trial_events(confirm=False), 1)
        self.app.update()
        self.assertEqual(core.trial_events(self.app._trial_links, trial.id), [])
        self.assertEqual(
            core.trial_rules(self.app._trial_links, trial.id),
            [{"map": live.map_name, "condition": ""}],
        )
        trials_text = " ".join(self._texts(self.app._trials_body))
        self.assertIn("CONDITION RULES (1)", trials_text)
        self.assertIn("No events planned yet", trials_text)

        upcoming = self._upcoming_current()
        self.app._save_trial_links(
            core.link_trial_event(self.app._trial_links, trial, upcoming.key)
        )
        self.app.update()
        self.assertEqual(self.app.clear_trial_events(trial.id, confirm=False), 1)
        self.app.update()
        self.assertEqual(core.trial_events(self.app._trial_links, trial.id), [])
        self.assertEqual(len(core.trial_rules(self.app._trial_links, trial.id)), 1)

    def test_event_card_trial_dialog_shows_and_unticks_rule_matches(self):
        trial = self._hairpin_trial()
        target = self._upcoming_current()
        self.app._save_trial_links(
            core.add_trial_rule({}, trial, {"condition": target.condition_name})
        )
        self.app._notebook.select(1)
        self.app.update()
        self.app.open_trial_link_dialog(target.key)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertTrue(dialog._vars[trial.id].get())
        labels = [label for key, label, _checked in dialog._rows if key == trial.id]
        self.assertEqual(labels, [f"{trial.name} · via condition rule"])
        dialog._apply()
        self.app.update()
        self.assertEqual(core.trial_events(self.app._trial_links, trial.id), [])
        self.assertEqual(
            core.trial_rules(self.app._trial_links, trial.id),
            [{"map": "", "condition": target.condition_name}],
        )

        self.app.open_trial_link_dialog(target.key)
        self.app.update()
        dialog = self._dialogs()[0]
        self.assertTrue(dialog._vars[trial.id].get())
        dialog._vars[trial.id].set(False)
        dialog._apply()
        self.app.update()
        self.assertNotIn(trial.id, self.app._trial_links)
        self.assertEqual(
            core.occurrence_trial_ids(self.app._trial_links, target.key), []
        )

    def test_returning_trial_inherits_rules_across_weeks(self):
        old_id = "weekly-trial:hairpin:1:111"
        target = self._upcoming_current()
        rule = {"map": "", "condition": target.condition_name}
        self.app._save_trial_links(
            {
                old_id: {
                    "trial_id": "hairpin",
                    "name": "Damage ARC using Hairpin",
                    "image_url": "",
                    "events": [],
                    "rules": [rule],
                }
            }
        )
        self.app.update()
        self.app._notebook.select(3)
        self.app.update()
        self.assertIn(
            "PLANNED FROM EARLIER WEEKS", " ".join(self._texts(self.app._trials_body))
        )
        self.app._on_fetch_done(self.payload, None, self.trials_payload, None)
        self.app.update()
        hairpin = self._hairpin_trial()
        self.assertEqual(core.trial_rules(self.app._trial_links, hairpin.id), [rule])
        self.assertEqual(self.app._trial_links[hairpin.id]["trial_id"], "hairpin")
        self.assertNotIn(old_id, self.app._trial_links)
        state = store.load_state()
        self.assertEqual(state["trial_links"][hairpin.id]["rules"], [rule])
        self.assertIn(
            hairpin.id, core.occurrence_trial_ids(self.app._trial_links, target.key)
        )


if __name__ == "__main__":
    unittest.main()

