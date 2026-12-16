# Arc Raiders · Map Conditions Viewer

A small desktop app (Python + tkinter, standard library only) that shows the
rolling map-conditions schedule published by
[`arcraiders.com/external-api/map-conditions`](https://arcraiders.com/external-api/map-conditions).
It lets you filter the schedule, see what is live right now, and **star + annotate**
conditions you want to remember.

![Live now tab](docs/screenshots/live.png)

## Features

- **Live now tab** — one row per map: what is active right now (progress bar +
  countdown until it ends) and the next upcoming change on that map. The
  time-window filter does not hide live items here.
- **Schedule tab** — every occurrence the API provides (grouped by local day
  and hourly slot) with `LIVE` / countdown / `ENDED` markers, colored
  `MAJOR` / `MINOR` badges and per-card countdowns.
- **Saved ★ tab** — your starred map+condition pairs with their next occurrence,
  a note preview, and **Export / Import JSON** backup + *Clear all*.
- **Filters** — free-text search (map or condition), time window (`Live now`,
  `Next 6 h`, `Next 12 h`, `Next 24 h`, `All upcoming`, `Everything incl.
  ended`), condition type (`All`/`Major`/`Minor`), multi-select **Maps**,
  multi-select **Conditions**, *Only starred ★*, *Has note ✎*, and *Reset
  filters*. Filters, favorites, notes and region persist between runs.
- **Remember + notes** — click `☆ Save` to star a map+condition pair (it stays
  starred across recurring slots and as the API window rolls forward); click
  `Note…` / `Edit note…` to attach a note. Notes are shown as snippets on
  matching cards and in full on the Saved tab.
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

Stars/notes are keyed by `"<Map>::<Condition>"`, so they apply to every
occurrence of that pair and survive the rolling API window.

## Project layout

```
main.py                     entry point (`python3 main.py`)
arc_conditions/
  api.py                    fetch + 60 s in-memory cache + ApiError
  core.py                   pure logic: parsing, region guess, filters, slots, formatting
  store.py                  JSON persistence (favorites, notes, filters, region)
  ui.py                     tkinter UI (Live now / Schedule / Saved tabs, note dialog)
tests/
  test_core.py              parsing, region guessing, filters, grouping, formatting
  test_store_api.py         persistence round-trips, corrupt files, API cache/errors
docs/screenshots/           screenshots used in this README
```

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

The tests need no display and no network (the API cache tests use a stub
opener).

## Limitations / notes

- The visible future is limited by the API (~41 hourly slots per region per
  fetch); the app shows everything the feed contains.
- No per-occurrence notes: notes attach to a map+condition pair.
- Icons are not rendered (SVG); see above.
- Refresh relies on the upstream API staying reachable and on its current JSON
  shape; unexpected payloads are reported in the footer instead of crashing.

