# Arc Raiders · Map Conditions & Weekly Trials Planner

A small desktop app (Python + tkinter, standard library only) that shows the
rolling map-conditions schedule published by
[`arcraiders.com/external-api/map-conditions`](https://arcraiders.com/external-api/map-conditions)
and the weekly trials from the
[MetaForge ARC Raiders API](https://metaforge.app/arc-raiders/weekly-trials).
It lets you filter the schedule, see what is live right now, **star + annotate**
single day/time slots, and **plan weekly trials** by attaching schedule events
to each trial (and seeing the trials on each event card) — or by assigning
**map / condition rules** to a trial so matching slots show it automatically,
even after events expire.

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
  with its date range, live/upcoming/ended status and the region it was saved
  for (e.g. `… · Europe`, shown whether or not that region is the selected
  one; legacy slots without a recorded region and no longer in any feed show
  “no longer in the current API window”), its note, and **Export / Import
  JSON** backup + *Clear all*.
- **Trials ⚑ tab** — this week’s 5 ARC Raiders weekly trials (plus upcoming
  weeks via a week selector) with thumbnail, type, multiplier, goals, optional
  map hint, `Guide ↗` link, `Add event…` and `Map/condition…`. Each trial
  lists its planned events (map · condition · day/time with live/countdown
  status, region label and a ✕ to unlink); to keep the cards compact only
  events that are running right now are shown by default — highlighted with a
  green `LIVE` badge and live-green bold text — and each card has `▸ Show
  upcoming (N)` and `▸ Show past (N)` toggle buttons (`▾ Hide … (N)` when
  open) for the rest. Trials with planned events also show a `PLANNED EVENTS
  (N)` header with a **Clear all events** button that removes every event of
  that one trial (with a confirmation). Condition rules are listed under
  `CONDITION RULES (N)` with a ✕ per rule, a **Clear rules** button (with a
  confirmation) and a hint showing how many upcoming/live slots they match
  right now.
- **Event ↔ trial planning (both ways)** — every Schedule / Live now card has
  a `⚑ Trial…` button to tick which weekly trials that slot is planned for,
  and shows attached trials as chips (`⚑ Damage ARC using Hairpin` +
  thumbnail). Trials with a matching map/condition rule appear on the card
  automatically — no per-occurrence event needed.
- **Summary tab** — this week’s 5 trials as artwork cards in one horizontal
  row of equal height, with your current points drawn where each card’s
  artwork prints “0” (score glyph detected per image, erased by inpainting the
  photo, replaced by cream monoline digits in the same slashed style at the
  full glyph height — no capsule, no font file) and one of the card’s printed
  stars painted gold per trial goal reached (1,000 / 2,000 / 3,000 pts → 1–3
  yellow stars), plus a progress bar and compact progress text,
  planned-events count and a `Points: …` button pinned to the card bottom
  (clicking the artwork edits the score too). Artwork size adapts to the
  window, and each card is trimmed to its visible container so all cards
  render at the same height. The header shows the window countdown, total
  points and goals reached for the week.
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
- **Freshness** — background fetch (UI never blocks), auto-refresh when the
  hour rolls over (conditions rotate on the hour; the fetch fires a few
  seconds past the UTC boundary to sidestep the upstream `cache-control:
  max-age=60`), a 60 s retry if a fetch fails, manual `⟳ Refresh` / `F5`,
  status line with last update time and the next auto-refresh time, error
  banner that keeps the last good data, and a footer showing how far ahead
  the feed currently reaches. Re-renders (auto-refresh, filter changes, tab
  switches) keep each tab’s scroll position.

| Schedule | Saved |
|---|---|
| ![Schedule tab](docs/screenshots/schedule.png) | ![Saved tab](docs/screenshots/saved.png) |

![Trials tab with a planned event](docs/screenshots/trials.png)

![Summary tab with this week’s trials in one row, totals and scores drawn directly on the artwork](docs/screenshots/summary.png)

## Requirements

- **Windows**: download the prebuilt installer from
  [GitHub Releases](https://github.com/dtorrero/arcRaidersAPI/releases/latest)
  — it bundles Python, Tcl/Tk and Pillow, so nothing else needs installing.
- **From source**: Python 3.10 or newer with `tkinter` (on Linux often a
  separate package, e.g. `python3-tk`; Windows/macOS Python installers include
  it).
- No required third-party packages — only the standard library (`urllib`,
  `tkinter`, `json`, `unittest`, …).
- Optional: **Pillow** (`pip install pillow`) to show weekly-trial thumbnails
  and draw your points over the trial artwork’s “0” (MetaForge serves WebP,
  which Tk cannot decode); without it the app is fully functional text-only.
- Optional: **certifi** (`pip install certifi`) adds Mozilla’s CA bundle to the
  HTTPS trust store (the system store is always used as well). The Windows
  installer bundles it so HTTPS works even on machines with a stale Windows
  root store; source runs use the OS store plus certifi when present.

## Run

```bash
python3 main.py                          # start the app (Windows: py -3 main.py)
python3 main.py --install-menu-entry     # add “Arc Raiders Conditions” to the KDE/GNOME menu / Windows Start menu
python3 main.py --uninstall-menu-entry   # remove the menu entry again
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
XWayland on Wayland sessions, where the same hints apply).

### Application-menu entry (KDE/GNOME)

Add “Arc Raiders Conditions” to the application launcher/menu (and pin it there):

```bash
python3 main.py --install-menu-entry     # writes the .desktop file + icon, refreshes the menu cache
python3 main.py --uninstall-menu-entry   # removes both again
```

The installer writes (honouring `$XDG_DATA_HOME` when set):

- `~/.local/share/applications/arcraiders-conditions.desktop` — with `Exec`/`Path`
  pointing at this checkout (re-run the installer if you move the repo),
  `Icon=arcraiders-conditions`, `StartupWMClass=arcraiders-conditions`,
  `Categories=Game;`
- `~/.local/share/icons/hicolor/64x64/apps/arcraiders-conditions.png`
- and rebuilds the KDE/GNOME caches (`kbuildsycoca6`/`kbuildsycoca5`,
  `update-desktop-database`) so the entry shows up immediately.

### Windows: installer, bundle and updates

The Windows release is a self-contained **PyInstaller + Inno Setup** bundle
built by GitHub Actions (everything for it lives in `packaging/windows/`, the
Windows-only runtime code in `arc_conditions/windows.py` and
`arc_conditions/updates.py`):

- **Install** — download `ArcRaidersConditions-Setup-<version>.exe` from
  [Releases](https://github.com/dtorrero/arcRaidersAPI/releases/latest) and run
  it. Per-user install without admin rights into
  `%LOCALAPPDATA%\Programs\ArcRaidersConditions`, with a Start-Menu shortcut
  `Arc Raiders Conditions` (optional desktop shortcut) and an uninstaller in
  *Apps & features*. No Python, pip or other packages are needed on the PC.
- **Portable** — the `dist\ArcRaidersConditions\` folder from the CI artifact
  runs directly with `ArcRaidersConditions.exe` (state still lives in
  `%APPDATA%` / `%LOCALAPPDATA%`).
- **Updates** — the installer uses a fixed AppId, so a newer setup upgrades an
  existing install in place (running app closed automatically, Start-Menu
  shortcut replaced, no uninstall needed). User data in `%APPDATA%` and the
  image cache in `%LOCALAPPDATA%\arcraiders-map-conditions\` are untouched.
  Windows builds also check `releases/latest` once at startup in the background
  and show a slim banner “Update available: vX.Y.Z — Download / ✕” when a newer
  release exists; **Download** opens the release asset and **✕** remembers the
  skipped version (`skipped_update` in `state.json`).
- **Polish** — per-monitor DPI awareness, an explicit AppUserModelID so the
  taskbar shows the app icon, and a startup window clamped to the logical screen
  size.
- **HTTPS trust** — the bundle ships Mozilla’s CA bundle (`certifi`) on top of
  the Windows certificate store (`arc_conditions/tls.py`), so API, trial-image
  and update requests verify correctly even on fresh/offline Windows images
  whose root store is missing newer roots (e.g. Let’s Encrypt’s cross-signed
  chain).
- **Source runs** — `py -3 main.py` works with the python.org installer
  (`py -m pip install pillow` for artwork). `py -3 main.py
  `--install-menu-entry` creates
  `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Arc Raiders Conditions.lnk`
  via PowerShell (`pythonw.exe`, no
  console window) and `--uninstall-menu-entry` removes it.
- **Releasing** — bump `__version__` in `arc_conditions/__init__.py`, then
  `git tag vX.Y.Z && git push origin main --tags`; CI checks the tag matches the
  version and attaches `ArcRaidersConditions-Setup-X.Y.Z.exe` to the GitHub
  Release. Local build steps are in `packaging/windows/README.md`.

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

## Weekly trials (MetaForge)

The **Trials ⚑** tab shows the ARC Raiders weekly trials (5 per week) and lets
you plan them: attach schedule slots to a trial, and each Schedule/Live card
shows the trials attached to it.

Data comes from the **MetaForge ARC Raiders API**:
`GET https://metaforge.app/api/arc-raiders/weekly-trials` (plain JSON via
`urllib`, cached for 1 h). One response contains everything needed:

- `data` — the 5 running (`is_active`) and 5 next-week (`upcoming`) trials plus
  a catalog; each scheduled trial has `id`
  (`weekly-trial:<trial_id>:<objective_id>:<window_id>`), `name`, `type`,
  `multiplier`, `milestones`, `image_url`, `guide_link`, optional `map_names`,
  `window_start` / `window_end`.
- `weeks` — the season’s weeks (`season`, `week`, `start`, `end`, `state`:
  `past`/`active`/`upcoming`, 5 trials each) → the week selector in the tab.
- `activeWindowEnd` / `nextWindowStart` — epoch seconds of the running and next
  weekly window (windows run Tuesday 10:00 UTC → Tuesday 10:00 UTC).

Why this source: the same data is also exposed by `WWW::MetaForge::ArcRaiders`
(Perl) and `@justinjd00/arc-raiders-api` (TypeScript), which are both wrappers
around this API (the Perl source is how the endpoint and field names were
identified); scraping the `metaforge.app/arc-raiders/weekly-trials` page
directly is not practical because it is a JS-rendered app (plain HTTP returns
only meta tags). Calling the REST endpoint from Python needs no extra runtime
or dependency.

**Images**: `image_url` points to WebP files on `static.metaforge.app`. Tk cannot
decode WebP by itself, so trial thumbnails use **Pillow** when it is installed
(`pip install pillow`, cached under
`$XDG_CACHE_HOME/arcraiders-map-conditions/trial-images/`); without Pillow the
tab works text-only with a ⚑ placeholder.

**Points**: each trial card has a `Set points…` / `Points: 1,750` button that
opens a small dialog to store your current score for that trial (commas and
spaces are fine; `Clear` removes it). The card then shows a progress bar
towards the highest milestone plus the milestone status — e.g.
`1,500 pts · 1,000 ✓ · next goal 2,000 (500 to go) · 3,000`, or
`3,400 pts · all goals reached ✓ (1,000 / 2,000 / 3,000)`. Scores belong to
one trial id (i.e. one week) and are stored as `"trial_points": { "<trial
id>": 1500 }` in `state.json` (included in Export/Import JSON).

The **Summary** tab shows this week’s trials in a single horizontal row of
artwork cards with your score drawn where the artwork prints “0”: the cream
score glyph is detected per image (its position differs between cards),
erased by inpainting the surrounding photo, and your points are drawn in its
place as cream monoline stroke digits (slashed zero, thick rounded strokes,
full glyph height) matching the printed glyph’s style — directly on the
photo, without a capsule or any font file. Each trial goal reached paints
one of the card’s three printed stars gold, left to right (1,000 → 1 star,
2,000 → 2, 3,000 → 3; star positions are derived from the card’s visible
bbox, so they work on every template). The MetaForge cards are RGBA canvases
with transparent margins that differ per template (map-specific cards with a
header tab are taller), so each image is trimmed to its visible container and
fitted into the same box: every card renders at the same height, with the
taller template scaled to match. The artwork size adapts to the window width
so all five cards stay next to each other (re-rendered shortly after
resizing); `points = 0` leaves the original “0” and grey stars. Below the
artwork each card shows the trial name, progress bar and compact progress,
planned-events count and a `Points: …` button; all card rectangles share one
height with the buttons aligned at the bottom, and the artwork itself is
clickable to edit the score. The header summarises the window end, total
points and goals reached for the week. Drawing the score needs Pillow and the
cached artwork; without them the tab falls back to text-only cards.

**Planning**: in the Trials tab click **Add event…** on a trial to tick any
upcoming/live map · condition · day/time slot. The picker has a **region
checkbox per region** (only the currently selected region is ticked when it
opens, tick more regions to list their events too) so events from several
regions can be attached to the same trial at once; each region's rows are
grouped under its own header. The picker also has a search box and a **Select
all shown (N)** checkbox that ticks every row currently listed — e.g. search
“matriarch”, tick it and all matching slots are attached at once (rows hidden
by the search or by an unticked region keep their state, so unticking a
region does not unlink its events). On any Schedule/Live card click **⚑
Trial…** to tick which trials that slot is for. Chips on the cards and the
event rows on the trials show the links both ways, and trial event rows are
labelled with their region (e.g. `… · Europe`); an event that is currently
running is highlighted in the trial's list with a green `LIVE` badge and
live-green bold text (it appears/disappears on the tick as the event starts and
ends, for any region). Each trial card shows only its running events by default
and collapses the rest behind per-card `▸ Show upcoming (N)` and `▸ Show past
(N)` buttons (`▾ Hide … (N)` when expanded; past also holds links that left the
feed), keeping the expanded/collapsed state while the app is open. When
attached events have
ended (or left the API window of their region) the Trials tab offers a **Clear
ended events (N)** button that removes those stale links from all trials after
a confirmation; upcoming events of other regions are kept. Each trial card
that has planned events has its own **Clear all events** button (in the
`PLANNED EVENTS (N)` header of the events list) which removes every link of
that trial after a confirmation — running, upcoming and past/out-of-window
alike — leaving other trials' plans untouched.

**Condition rules**: instead of adding individual events (and having to re-add
them once they expire), click **Map/condition…** on a trial to assign a map, a
condition or both. A rule with only a map matches every occurrence on that
map, a condition-only rule matches that condition on every map, and a rule
with both requires both. Matching slots are treated as planned for the trial —
the `⚑ <trial>` chip and `⚑ Trials…` button appear on their Schedule/Live
cards automatically as the rolling API window refreshes — while the trial card
lists each rule under `CONDITION RULES (N)` (with a ✕ per rule, **Clear rules**
and a hint counting the upcoming/live slots the rules currently match). Rules
keep working independently of events: clearing ended events or all events of a
trial never removes its rules, and rule-only trials stay listed (and appear
under “PLANNED FROM EARLIER WEEKS” for older weeks). In the `⚑ Trial…` dialog
on a card, trials matched by a rule are ticked and labelled `… · via condition
rule`; unticking one removes the matching rule for that slot. Because rules are
stored with the trial's stable `trial_id`, they carry over automatically when
the same trial returns in a later week (the old entry's events stay in the
archive). Links are stored in `state.json` as
`"trial_links": { "<trial id>": { "trial_id": "<stable id>", "name": …, "image_url": …, "events": [ "<Map>::<Condition>::<start UTC>", … ], "rules": [ { "map": "<Map or empty>", "condition": "<Condition or empty>" }, … ] } }`
(the name/image snapshot keeps older-week plans readable after the trial leaves
the feed; those appear under “PLANNED FROM EARLIER WEEKS”).

Attribution: trial data and images are maintained by the MetaForge team and
community contributors — https://metaforge.app/arc-raiders (required for public
use; contact them before any monetised use). The tab shows this attribution
line as well.

## Saved state

Favorites, notes, filters and the chosen region are stored as JSON:

| OS | Path |
|---|---|
| Linux | `$XDG_CONFIG_HOME/arcraiders-map-conditions/state.json` (default `~/.config/…`) |
| macOS | `~/Library/Application Support/arcraiders-map-conditions/state.json` |
| Windows | `%APPDATA%\arcraiders-map-conditions\state.json` |

A corrupt or missing file falls back to defaults without crashing; writes are
atomic (temp file + rename). *Export JSON…* / *Import JSON…* on the Saved tab
back up or restore favorites, notes, trial links, trial points, filters and
region.

Stars/notes are keyed per element by `"<Map>::<Condition>::<start UTC>"`
(e.g. `Pendola Pass::Ceasefire::2026-12-16T13:00:00Z`), so each day/time slot
keeps its own star and note. `"favorite_regions"` records the region each
saved slot was starred in, so the Saved tab can still label it (e.g. `…
· Europe`) after you switch regions; slots that have left every region's
rolling API window stay in the file and are shown as “no longer in the
current API window” until you remove them. Older state files have no
`"favorite_regions"`: for those, the region is inferred from the current feed
while the slot is still in it. Older pair-level keys from the first version
(`"<Map>::<Condition>"`) are dropped on load.

Weekly-trial data lives in the same file: `"trial_links"` maps a trial id to
its name/image/stable-`trial_id` snapshot, the planned occurrence keys and the
map/condition `rules`, and `"trial_points"` maps a trial id to your current
points (one entry per trial/week).

## Project layout

```
main.py                     entry point (`python3 main.py`)
arc_conditions/
  api.py                    fetch + caches for map conditions (60 s) and trials (1 h) + ApiError
  core.py                   pure logic: parsing, region guess, filters, slots, formatting,
                            filter summaries, trials + trial/event link and rule helpers
  store.py                  JSON persistence (favorites, notes, trial links, filters, region)
  desktop.py                menu-entry installer (Linux .desktop file + icon + cache refresh;
                            Windows calls are routed to windows.py)
  tls.py                    shared HTTPS trust: OS store + certifi CA bundle, opener
  windows.py                Windows-only helpers: DPI/AppUserModelID, Start-Menu shortcut
  updates.py                update check against the GitHub Releases API
  trial_images.py           trial image download/cache, Pillow thumbnails and the
                            score-over-artwork overlay (glyph detection, stroke digits,
                            gold stars)
  ui.py                     tkinter UI (Live now / Schedule / Saved ★ / Trials ⚑, dialogs)
  assets/icon.png           64x64 window icon (also used by the menu entry)
packaging/windows/          Windows bundle + installer (PyInstaller spec, Inno Setup script,
                            icon.ico, build notes)
.github/workflows/          CI: tests (Linux + Windows) and the Windows installer/release build
tests/
  test_core.py              parsing, region guessing, filters, grouping, formatting
  test_desktop.py           menu-entry rendering, Exec quoting, XDG install/uninstall
  test_windows.py           Windows shortcut paths/script, pythonw/frozen command, dispatch
  test_updates.py           version compare + GitHub release parsing
  test_tls.py               SSL context caching, certifi bundle loading, shared opener
  test_store_api.py         persistence round-trips, corrupt files, API cache/errors
  test_ui.py                display-dependent UI tests (skipped without a display)
docs/screenshots/           screenshots used in this README
```

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

- `test_core.py` / `test_store_api.py` / `test_desktop.py` / `test_windows.py` /
  `test_updates.py` / `test_tls.py` need no display and no network (the API
  cache, update and TLS tests use stub openers; the Windows shortcut tests
  inject a script runner).
- `test_ui.py` drives the real UI with a stub payload: it checks that every
  filter checkbox is visible and clickable at the default window size, performs
  real clicks to select a map + condition, verifies stars/notes are per
  day/time slot, covers the empty-state explanations, the Trials tab / week
  selector / event↔trial linking dialogs, and verifies the X11 `WM_CLASS` /
  `_NET_WM_ICON` hints. (Core/API tests also cover trial parsing, trial/event
  link helpers, trials caching and the trial-image cache.) It is skipped
  automatically when Tk cannot open a display; on a headless machine run it
  with `xvfb-run -a python3 -m unittest tests.test_ui`.

## Limitations / notes

- The visible future is limited by the API (~41 hourly slots per region per
  fetch); the app shows everything the feed contains.
- Saved slots from earlier days remain listed in the Saved tab (marked “no
  longer in the current API window”, or with their region when they were
  saved for a different region) until removed; they are not pruned
  automatically.
- Icons are not rendered (SVG); see above.
- Weekly-trial data and images come from MetaForge (community-maintained,
  see attribution above), not from an official ARC Raiders endpoint; the API
  only populates a map hint for a few trials (`map_condition` is always
  empty), so trial → event planning is manual.
- Trial thumbnails require Pillow (WebP); without it the Trials tab shows a
  ⚑ placeholder.
- Refresh relies on the upstream API staying reachable and on its current JSON
  shape; unexpected payloads are reported in the footer instead of crashing.

