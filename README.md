# Arc Raiders · Map Conditions Viewer

A small desktop app (Python + tkinter, standard library only) that shows the
rolling map-conditions schedule published by
[`arcraiders.com/external-api/map-conditions`](https://arcraiders.com/external-api/map-conditions).
It lets you filter the schedule, see what is live right now, and **star + annotate**
conditions you want to remember.

![Live now tab](docs/screenshots/live.png)

## Features

- **Live now tab** — one row per map: what is active right now (progress bar +
  countdown until it ends) and the next upcoming change on that map. Live cards
  ignore the time-window filter; the “Next:” line respects it and says so when
  the next item falls outside the selected window.
- **Schedule tab** — every occurrence the API provides (grouped by local day
  and hourly slot) with `LIVE` / countdown / `ENDED` markers, colored
  `MAJOR` / `MINOR` badges and per-card countdowns. The header shows the match
  count plus a one-line summary of the active filters, and an empty result
  explains *which* filter is hiding items (e.g. “No conditions selected”, or
  “1 occurrence matches your other filters but falls outside the ‘Next 6 h’
  time window” with a *Show all upcoming* button).
- **Saved ★ tab** — every saved day/time slot (map + condition + start time)
  with its date range and live/upcoming/ended status (or “no longer in the
  current API window”), its note, and **Export / Import JSON** backup +
  *Clear all*.
- **Filters** — free-text search (map or condition), time window (`Live now`,
  `Next 6 h`, `Next 12 h`, `Next 24 h`, `All upcoming`, `All (incl. ended)`),
  condition type (`All`/`Major`/`Minor`), multi-select **Maps**, multi-select
  **Conditions**, *Only starred ★*, *Has note ✎*, and *Reset filters*. All
  checkboxes are visible in the sidebar at the default window size (two-column
  lists, single scroll area). Filters, favorites, notes and region persist
  between runs.
- **Remember + notes** — every card in the app (one map + condition + day/time
  slot) has its own `☆ Save` and `Note…` buttons: stars and notes apply to
  **that exact slot**, not to all occurrences of the map+condition pair.
  Notes are shown as a snippet on the card and in full on the Saved tab; the
  note dialog title shows the slot’s day and time range.
- **Region selector** — auto-detected from your system timezone, switchable
  between `Europe`, `North America`, `Brazil`, `East Asia`, `Oceania`.
- **Freshness** — background fetch (UI never blocks), auto-refresh every 60 s
  (matching upstream `cache-control: max-age=60`), manual `⟳ Refresh`,
  status line with last update time, error banner that keeps the last good
  data, and a footer showing how far ahead the feed currently reaches.

| Schedule | Saved |
|---|---|
| ![Schedule tab](docs/screenshots/schedule.png) | ![Saved tab](docs/screenshots/saved.png) |

## Requirements

- Python 3.10 or newer with `tkinter` (on Linux often a separate package, e.g.
  `python3-tk`; Windows/macOS Python installers include it).
- No third-party packages — only the standard library (`urllib`, `tkinter`,
  `json`, `unittest`, …).

## Run

```bash
python3 main.py
```

Keyboard: `F5` refresh · `Ctrl+F` focus search · `Esc` close note dialog ·
`Ctrl+Enter` save note.

## Window identity, taskbar entry and icon (Linux/KDE)

tkinter gives every window the generic X11 class `WM_CLASS = ("tk", "Tk")` and
no icon. Desktop environments match windows to `.desktop` entries by that class
(`StartupWMClass`), so if another Tk app on your system claims
`StartupWMClass=Tk` (for example a `~/.local/share/applications/jelaid.desktop`
from another Python/tkinter project), KDE Plasma will show this window with
**that** app's icon and merge it into that app's taskbar slot.

This app avoids the collision:

- It is created with `baseName`/`className` `arcraiders-conditions`, so the
  window reports `WM_CLASS = ("arcraiders-conditions", "Arcraiders-conditions")`
  — a class no other desktop entry claims.
- It sets its own window icon (`arc_conditions/assets/icon.png`, 64/32/16 px
  via `wm iconphoto`, i.e. the `_NET_WM_ICON` hint).

So it gets its own taskbar entry and icon without any setup (it runs under
XWayland on Wayland sessions, where the same hints apply). Optionally install a
desktop entry so it also has a proper name/icon and can be pinned:

```bash
cp assets/arcraiders-conditions.desktop ~/.local/share/applications/
mkdir -p ~/.local/share/icons/hicolor/64x64/apps
cp arc_conditions/assets/icon.png ~/.local/share/icons/hicolor/64x64/apps/arcraiders-conditions.png
```

Adjust `Exec=`/`Path=` in the `.desktop` file if you move the repo; keep
`StartupWMClass=arcraiders-conditions`.

## What the API gives us

`GET https://arcraiders.com/external-api/map-conditions` returns
`{"conditions": [...]}` where each entry looks like:

```json
{
  "type": "minor",
  "conditionName": "Bird City",
  "mapDisplayName": "Buried City",
  "regions": {
    "europe": { "start": "2026-12-15T19:00:00.000Z", "end": "2026-12-15T20:00:00.000Z" },
    "north-america": { "start": "2026-12-16T02:00:00.000Z", "end": "2026-12-16T03:00:00.000Z" }
  },
  "iconUrl": "https://arcraiders.com/icons/map-conditions/bird-city.svg"
}
```

Observed behaviour:

- 7 maps (`Buried City`, `Dam Battlegrounds`, `Pendola Pass`, `Riven Tides`,
  `Spaceport`, `Stella Montis`, `The Blue Gate`) and 17 conditions
  (10 `major`, 7 `minor`; a condition's type is fixed).
- Each region has **41 consecutive hourly slots** (1–2 h long windows, no gaps)
  in a **rolling window** refreshed upstream: old hours drop off the front and
  new ones are appended. At any moment that means roughly **25–41 hours ahead**
  depending on how far that region's window has rolled — not a fixed 24 h
  window, and the feed simply has nothing beyond its horizon. The footer always
  shows the current end of the feed.
- Most entries cover all 5 regions, but some only cover a subset; entries
  without the selected region are skipped.
- The endpoint sends **no CORS headers**, which is why a browser app would need
  a proxy; this is a desktop app, so Python fetches it directly.
- `iconUrl` points to SVG icons; tkinter cannot rasterize SVG without extra
  dependencies, so the UI uses colored `MAJOR` / `MINOR` badges instead.

## Saved state

Favorites, notes, filters and the chosen region are stored as JSON:

| OS | Path |
|---|---|
| Linux | `$XDG_CONFIG_HOME/arcraiders-map-conditions/state.json` (default `~/.config/…`) |
| macOS | `~/Library/Application Support/arcraiders-map-conditions/state.json` |
| Windows | `%APPDATA%\arcraiders-map-conditions\state.json` |

A corrupt or missing file falls back to defaults without crashing; writes are
atomic (temp file + rename). *Export JSON…* / *Import JSON…* on the Saved tab
back up or restore favorites, notes, filters and region.

Stars/notes are keyed per element by `"<Map>::<Condition>::<start UTC>"`
(e.g. `Pendola Pass::Ceasefire::2026-12-16T13:00:00Z`), so each day/time slot
keeps its own star and note. Saved slots that have left the rolling API
window stay in the file and are shown in the Saved tab as “no longer in the
current API window” until you remove them. Older pair-level keys from the
first version (`"<Map>::<Condition>"`) are dropped on load.

## Project layout

```
main.py                     entry point (`python3 main.py`)
arc_conditions/
  api.py                    fetch + 60 s in-memory cache + ApiError
  core.py                   pure logic: parsing, region guess, filters, slots, formatting,
                            filter summaries / empty-result explanations
  store.py                  JSON persistence (favorites, notes, filters, region)
  ui.py                     tkinter UI (Live now / Schedule / Saved tabs, note dialog)
  assets/icon.png           64x64 window icon (also used by the desktop entry)
assets/
  arcraiders-conditions.desktop   optional Linux/KDE desktop entry
tests/
  test_core.py              parsing, region guessing, filters, grouping, formatting
  test_store_api.py         persistence round-trips, corrupt files, API cache/errors
  test_ui.py                display-dependent UI tests (skipped without a display)
docs/screenshots/           screenshots used in this README
```

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

- `test_core.py` / `test_store_api.py` need no display and no network (the API
  cache tests use a stub opener).
- `test_ui.py` drives the real UI with a stub payload: it checks that every
  filter checkbox is visible and clickable at the default window size, performs
  real clicks to select a map + condition, verifies stars/notes are per
  day/time slot, covers the empty-state explanations,
  and verifies the X11 `WM_CLASS` / `_NET_WM_ICON` hints. It is skipped
  automatically when Tk cannot open a display; on a headless machine run it
  with `xvfb-run -a python3 -m unittest tests.test_ui`.

## Limitations / notes

- The visible future is limited by the API (~41 hourly slots per region per
  fetch); the app shows everything the feed contains.
- Saved slots from earlier days remain listed in the Saved tab (marked “no
  longer in the current API window”) until removed; they are not pruned
  automatically.
- Icons are not rendered (SVG); see above.
- Refresh relies on the upstream API staying reachable and on its current JSON
  shape; unexpected payloads are reported in the footer instead of crashing.

