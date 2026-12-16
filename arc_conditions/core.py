"""Pure data logic for the Arc Raiders map-conditions viewer.

This module deliberately avoids tkinter and network access so it can be
unit-tested with the standard library only.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

REGIONS = ("europe", "north-america", "brazil", "east-asia", "oceania")

REGION_LABELS = {
    "europe": "Europe",
    "north-america": "North America",
    "brazil": "Brazil",
    "east-asia": "East Asia",
    "oceania": "Oceania",
}

MAP_ORDER = (
    "Buried City",
    "Dam Battlegrounds",
    "Pendola Pass",
    "Riven Tides",
    "Spaceport",
    "Stella Montis",
    "The Blue Gate",
)

KINDS = ("all", "major", "minor")
KIND_LABELS = {"all": "All", "major": "Major", "minor": "Minor"}

WINDOW_LABELS = {
    "live": "Live now",
    "6h": "Next 6 h",
    "12h": "Next 12 h",
    "24h": "Next 24 h",
    "upcoming": "All upcoming",
    "all": "All (incl. ended)",
}
WINDOW_SPANS = {
    "6h": timedelta(hours=6),
    "12h": timedelta(hours=12),
    "24h": timedelta(hours=24),
}

PAIR_SEP = "::"


@dataclass(frozen=True)
class Occurrence:
    """One map + condition pair scheduled in one region's time window."""

    map_name: str
    condition_name: str
    kind: str
    region: str
    start: datetime
    end: datetime

    @property
    def pair_key(self) -> str:
        return pair_key(self.map_name, self.condition_name)

    @property
    def key(self) -> str:
        """Identity of this exact slot: map + condition + start time (UTC)."""
        return occurrence_key(self.map_name, self.condition_name, self.start)

    def status(self, now: datetime) -> str:
        if self.start <= now < self.end:
            return "live"
        if now < self.start:
            return "upcoming"
        return "ended"


def pair_key(map_name: str, condition_name: str) -> str:
    return f"{map_name}{PAIR_SEP}{condition_name}"


def split_pair_key(key: str) -> tuple[str, str]:
    map_name, _, condition_name = key.partition(PAIR_SEP)
    return map_name, condition_name


OCCURRENCE_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def occurrence_key(map_name: str, condition_name: str, start: datetime) -> str:
    """Stable key for one occurrence: ``<Map>::<Condition>::<start UTC>``."""
    stamp = start.astimezone(timezone.utc).strftime(OCCURRENCE_TIME_FORMAT)
    return f"{map_name}{PAIR_SEP}{condition_name}{PAIR_SEP}{stamp}"


def split_occurrence_key(key: str) -> tuple[str, str, datetime]:
    """Parse an occurrence key; raises ``ValueError`` when it is not one."""
    parts = str(key).split(PAIR_SEP)
    if len(parts) != 3:
        raise ValueError(f"not an occurrence key: {key!r}")
    map_name, condition_name, stamp = parts
    if not map_name or not condition_name:
        raise ValueError(f"not an occurrence key: {key!r}")
    try:
        start = datetime.strptime(stamp, OCCURRENCE_TIME_FORMAT)
    except ValueError as exc:
        raise ValueError(f"not an occurrence key: {key!r}") from exc
    return map_name, condition_name, start.replace(tzinfo=timezone.utc)


def is_occurrence_key(key: Any) -> bool:
    try:
        split_occurrence_key(key)
    except (TypeError, ValueError):
        return False
    return True


def parse_timestamp(value: str) -> datetime:
    """Parse an API timestamp (``2026-12-15T19:00:00.000Z``) to aware UTC."""
    text = str(value).strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def map_rank(name: str) -> int:
    try:
        return MAP_ORDER.index(name)
    except ValueError:
        return len(MAP_ORDER)


def sort_key(occurrence: Occurrence) -> tuple:
    return (
        occurrence.start,
        map_rank(occurrence.map_name),
        occurrence.condition_name.casefold(),
        occurrence.end,
    )


def normalize(payload: Mapping[str, Any], region: str) -> list[Occurrence]:
    """Flatten the API payload into sorted occurrences for one region.

    Entries that do not cover ``region`` (or are malformed) are skipped; the
    upstream feed omits regions the condition does not run in.
    """
    if region not in REGIONS:
        raise ValueError(f"unknown region: {region!r}")
    if not isinstance(payload, Mapping):
        raise ValueError("payload is not a mapping")
    raw = payload.get("conditions")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise ValueError("payload has no 'conditions' list")

    seen: set[tuple[str, str, datetime]] = set()
    result: list[Occurrence] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        regions = item.get("regions")
        if not isinstance(regions, Mapping):
            continue
        window = regions.get(region)
        if not isinstance(window, Mapping):
            continue
        try:
            start = parse_timestamp(window["start"])
            end = parse_timestamp(window["end"])
        except (KeyError, TypeError, ValueError):
            continue
        map_name = str(item.get("mapDisplayName") or "").strip()
        condition = str(item.get("conditionName") or "").strip()
        kind = str(item.get("type") or "").strip().lower()
        if not map_name or not condition or kind not in ("major", "minor"):
            continue
        if end <= start:
            continue
        dedupe = (map_name, condition, start)
        if dedupe in seen:
            continue
        seen.add(dedupe)
        result.append(Occurrence(map_name, condition, kind, region, start, end))
    result.sort(key=sort_key)
    return result


def available_maps(occurrences: Iterable[Occurrence]) -> list[str]:
    names = {occ.map_name for occ in occurrences}
    return sorted(names, key=lambda name: (map_rank(name), name.casefold()))


def available_conditions(occurrences: Iterable[Occurrence]) -> list[str]:
    return sorted({occ.condition_name for occ in occurrences}, key=str.casefold)


BRAZIL_TZ_PREFIXES = (
    "America/Sao_Paulo",
    "America/Bahia",
    "America/Fortaleza",
    "America/Recife",
    "America/Maceio",
    "America/Manaus",
    "America/Belem",
    "America/Cuiaba",
    "America/Campo_Grande",
    "America/Porto_Velho",
    "America/Boa_Vista",
    "America/Rio_Branco",
    "America/Noronha",
    "America/Araguaina",
    "America/Santarem",
    "America/Argentina/",
    "America/Montevideo",
    "America/Santiago",
    "America/Asuncion",
    "America/La_Paz",
)

NORTH_AMERICA_TZ_OVERRIDES = ("Pacific/Honolulu", "Pacific/Midway", "America/Adak")


def region_for_tz(tz_name: str | None) -> str | None:
    """Map an IANA timezone name to the closest game region."""
    name = (tz_name or "").strip()
    if not name:
        return None
    if name in NORTH_AMERICA_TZ_OVERRIDES:
        return "north-america"
    if name in ("UTC", "GMT", "Etc/UTC", "Etc/GMT"):
        return "europe"
    if name.startswith(("Europe/", "Atlantic/", "Africa/")):
        return "europe"
    if name.startswith("America/"):
        return "brazil" if name.startswith(BRAZIL_TZ_PREFIXES) else "north-america"
    if name.startswith(("Asia/", "Indian/")):
        return "east-asia"
    if name.startswith(("Australia/", "Pacific/")):
        return "oceania"
    return None


def region_for_offset(hours: float) -> str:
    """Rough UTC-offset fallback when no timezone name is available."""
    if hours >= 9.5:
        return "oceania"
    if hours >= 4.0:
        return "east-asia"
    if hours >= -1.5:
        return "europe"
    if hours in (-2.0, -3.0):
        return "brazil"
    return "north-america"


def system_timezone_name(
    env: Mapping[str, str] | None = None,
    *,
    timezone_file: str = "/etc/timezone",
    localtime_path: str = "/etc/localtime",
) -> str | None:
    """Best-effort lookup of the system's IANA timezone name."""
    environment = os.environ if env is None else env
    tz_value = environment.get("TZ", "").lstrip(":").strip()
    if "/" in tz_value:
        return tz_value
    try:
        with open(timezone_file, "r", encoding="utf-8") as handle:
            name = handle.read().strip()
    except OSError:
        name = ""
    if "/" in name:
        return name
    try:
        target = os.path.realpath(localtime_path)
    except OSError:
        return None
    marker = "zoneinfo/"
    index = target.rfind(marker)
    if index != -1:
        candidate = target[index + len(marker):]
        if "/" in candidate:
            return candidate
    return None


def guess_region(
    tz_name: str | None = None,
    *,
    utc_offset_hours: float | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    """Pick a default region from the system timezone, then UTC offset."""
    if tz_name is None:
        tz_name = system_timezone_name(env=env)
    if tz_name:
        region = region_for_tz(tz_name)
        if region:
            return region
    if utc_offset_hours is None:
        offset = datetime.now().astimezone().utcoffset()
        utc_offset_hours = offset.total_seconds() / 3600 if offset else 0.0
    return region_for_offset(utc_offset_hours)


@dataclass(frozen=True)
class Filters:
    """Composable view filters.

    ``maps`` / ``conditions`` use ``None`` for "all"; a tuple (including an
    empty one) means an explicit selection, so an empty tuple matches nothing.
    """

    maps: tuple[str, ...] | None = None
    conditions: tuple[str, ...] | None = None
    kind: str = "all"
    window: str = "upcoming"
    search: str = ""
    only_starred: bool = False
    has_note: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "maps": None if self.maps is None else list(self.maps),
            "conditions": None if self.conditions is None else list(self.conditions),
            "kind": self.kind,
            "window": self.window,
            "search": self.search,
            "only_starred": self.only_starred,
            "has_note": self.has_note,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> "Filters":
        """Build filters from stored JSON, tolerating missing/garbage fields."""
        if not isinstance(raw, Mapping):
            return cls()

        def name_tuple(value: Any) -> tuple[str, ...] | None:
            if value is None:
                return None
            if isinstance(value, (list, tuple)):
                return tuple(str(item) for item in value if isinstance(item, str))
            return None

        kind = raw.get("kind")
        window = raw.get("window")
        search = raw.get("search")
        return cls(
            maps=name_tuple(raw.get("maps")),
            conditions=name_tuple(raw.get("conditions")),
            kind=kind if kind in ("all", "major", "minor") else "all",
            window=window if window in WINDOW_LABELS else "upcoming",
            search=search if isinstance(search, str) else "",
            only_starred=bool(raw.get("only_starred")),
            has_note=bool(raw.get("has_note")),
        )


def matches_window(occurrence: Occurrence, window: str, now: datetime) -> bool:
    """Whether ``occurrence`` passes the given time-window filter."""
    if window == "live":
        return occurrence.start <= now < occurrence.end
    if window == "upcoming":
        return occurrence.end > now
    span = WINDOW_SPANS.get(window)
    if span is None:  # "all" (or an unknown value) lets everything through
        return True
    return occurrence.end > now and occurrence.start <= now + span


def apply_filters(
    occurrences: Iterable[Occurrence],
    filters: Filters,
    now: datetime,
    favorites: Iterable[str] = (),
    notes: Mapping[str, str] | None = None,
) -> list[Occurrence]:
    """Return the occurrences matching ``filters``, sorted chronologically.

    ``favorites`` (occurrence keys) and ``notes`` (occurrence key -> text) are
    per day/time slot, i.e. one entry per card the UI shows.
    """
    fav = set(favorites or ())
    note_map = notes or {}
    query = filters.search.strip().casefold()
    matched: list[Occurrence] = []
    for occ in occurrences:
        if filters.maps is not None and occ.map_name not in filters.maps:
            continue
        if filters.conditions is not None and occ.condition_name not in filters.conditions:
            continue
        if filters.kind != "all" and occ.kind != filters.kind:
            continue
        if not matches_window(occ, filters.window, now):
            continue
        if query:
            if query not in occ.map_name.casefold() and query not in occ.condition_name.casefold():
                continue
        if filters.only_starred and occ.key not in fav:
            continue
        if filters.has_note and not str(note_map.get(occ.key, "")).strip():
            continue
        matched.append(occ)
    matched.sort(key=sort_key)
    return matched


@dataclass(frozen=True)
class EmptyExplanation:
    """Why a filtered view is empty, plus an optional suggested action."""

    text: str
    suggest_all_upcoming: bool = False


def describe_filters(
    filters: Filters,
    map_count: int | None = None,
    condition_count: int | None = None,
) -> str:
    """Short human-readable summary of the active filters."""
    parts = [f"Window: {WINDOW_LABELS.get(filters.window, filters.window)}"]

    def selection(names: tuple[str, ...] | None, label: str, total: int | None) -> str:
        if names is None:
            return f"{label}: all"
        if not names:
            return f"{label}: none"
        if total and len(names) > 2:
            return f"{label}: {len(names)}/{total}"
        return f"{label}: {', '.join(names)}"

    parts.append(selection(filters.maps, "Maps", map_count))
    parts.append(selection(filters.conditions, "Conditions", condition_count))
    if filters.kind != "all":
        parts.append(f"Type: {KIND_LABELS.get(filters.kind, filters.kind)}")
    if filters.search.strip():
        parts.append(f"Search: “{filters.search.strip()}”")
    if filters.only_starred:
        parts.append("Only starred ★")
    if filters.has_note:
        parts.append("Has note ✎")
    return " · ".join(parts)


def explain_empty(
    occurrences: Iterable[Occurrence],
    filters: Filters,
    now: datetime,
    favorites: Iterable[str] = (),
    notes: Mapping[str, str] | None = None,
) -> EmptyExplanation:
    """Explain why ``apply_filters`` returned nothing, suggesting what to relax."""
    if filters.maps is not None and not filters.maps:
        return EmptyExplanation("No maps selected — tick at least one map under MAPS.")
    if filters.conditions is not None and not filters.conditions:
        return EmptyExplanation(
            "No conditions selected — tick at least one condition under CONDITIONS."
        )

    items = list(occurrences)
    fav = list(favorites or ())
    note_map = notes or {}

    def found_with(candidate: Filters) -> int:
        return len(apply_filters(items, candidate, now, fav, note_map))

    def subject(count: int) -> str:
        if count == 1:
            return "1 occurrence"
        return f"{count} occurrences"

    def verb(count: int) -> str:
        return "matches" if count == 1 else "match"

    if filters.window not in ("upcoming", "all"):
        found = found_with(replace(filters, window="upcoming"))
        if found:
            label = WINDOW_LABELS.get(filters.window, filters.window)
            return EmptyExplanation(
                f"{subject(found)} {verb(found)} your other filters but "
                f"{'falls' if found == 1 else 'fall'} outside the “{label}” time window.",
                suggest_all_upcoming=True,
            )
    if filters.kind != "all":
        found = found_with(replace(filters, kind="all"))
        if found:
            label = KIND_LABELS.get(filters.kind, filters.kind).lower()
            return EmptyExplanation(
                f"{subject(found)} {verb(found)}, but none are “{label}” conditions."
            )
    if filters.search.strip():
        found = found_with(replace(filters, search=""))
        if found:
            return EmptyExplanation(
                f"{subject(found)} {verb(found)}, but none for the search "
                f"“{filters.search.strip()}”."
            )
    if filters.only_starred:
        found = found_with(replace(filters, only_starred=False))
        if found:
            return EmptyExplanation(
                f"{subject(found)} {verb(found)}, but none are starred — "
                "untick “Only starred ★”."
            )
    if filters.has_note:
        found = found_with(replace(filters, has_note=False))
        if found:
            return EmptyExplanation(
                f"{subject(found)} {verb(found)}, but none have a note — "
                "untick “Has note ✎”."
            )
    return EmptyExplanation("Nothing matches the current filters.")


@dataclass(frozen=True)
class Slot:
    """All occurrences that start at the same instant (one hourly slot)."""

    start: datetime
    end: datetime
    items: tuple[Occurrence, ...]

    def status(self, now: datetime) -> str:
        if self.start <= now < self.end:
            return "live"
        if now < self.start:
            return "upcoming"
        return "ended"


def group_slots(occurrences: Iterable[Occurrence]) -> list[Slot]:
    buckets: dict[datetime, list[Occurrence]] = {}
    for occ in occurrences:
        buckets.setdefault(occ.start, []).append(occ)
    slots: list[Slot] = []
    for start in sorted(buckets):
        items = tuple(sorted(buckets[start], key=sort_key))
        slots.append(Slot(start=start, end=max(item.end for item in items), items=items))
    return slots


def to_local(dt: datetime, tz: Any = None) -> datetime:
    return dt.astimezone(tz) if tz is not None else dt.astimezone()


def group_days(slots: Iterable[Slot], tz: Any = None) -> list[tuple[date, list[Slot]]]:
    """Group slots by their local calendar day."""
    groups: dict[date, list[Slot]] = {}
    for slot in slots:
        groups.setdefault(to_local(slot.start, tz).date(), []).append(slot)
    return [(day, groups[day]) for day in sorted(groups)]


def format_time_range(start: datetime, end: datetime, tz: Any = None) -> str:
    local_start = to_local(start, tz)
    local_end = to_local(end, tz)
    if local_start.date() == local_end.date():
        return f"{local_start:%H:%M}–{local_end:%H:%M}"
    return f"{local_start:%H:%M}–{local_end:%a %H:%M}"


def format_day_label(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


def format_countdown(delta: timedelta) -> str:
    """Compact duration such as ``<1m``, ``12m``, ``1h 05m`` or ``2d 4h``."""
    seconds = int(delta.total_seconds())
    if seconds <= 0:
        return "now"
    if seconds < 60:
        return "<1m"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes:02d}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


def countdown_text(occurrence: Occurrence, now: datetime) -> str:
    status = occurrence.status(now)
    if status == "live":
        return f"ends in {format_countdown(occurrence.end - now)}"
    if status == "upcoming":
        return f"starts in {format_countdown(occurrence.start - now)}"
    return f"ended {format_countdown(now - occurrence.end)} ago"


def slot_countdown_text(slot: Slot, now: datetime) -> str:
    status = slot.status(now)
    if status == "live":
        return f"ends in {format_countdown(slot.end - now)}"
    if status == "upcoming":
        return f"in {format_countdown(slot.start - now)}"
    return f"ended {format_countdown(now - slot.end)} ago"


def progress_fraction(occurrence: Occurrence, now: datetime) -> float:
    total = (occurrence.end - occurrence.start).total_seconds()
    if total <= 0:
        return 0.0
    done = (now - occurrence.start).total_seconds()
    return max(0.0, min(1.0, done / total))


def find_occurrence(
    occurrences: Iterable[Occurrence], key: str
) -> Occurrence | None:
    """Return the occurrence whose :attr:`Occurrence.key` equals ``key``."""
    for occ in occurrences:
        if occ.key == key:
            return occ
    return None


def next_starting_after(
    occurrences: Iterable[Occurrence], map_name: str, now: datetime
) -> Occurrence | None:
    """Earliest occurrence on ``map_name`` that has not started yet."""
    candidates = [occ for occ in occurrences if occ.map_name == map_name and occ.start > now]
    return min(candidates, key=lambda occ: occ.start, default=None)


def data_horizon(occurrences: Iterable[Occurrence]) -> datetime | None:
    """The latest ``end`` timestamp present in the feed."""
    ends = [occ.end for occ in occurrences]
    return max(ends, default=None)



