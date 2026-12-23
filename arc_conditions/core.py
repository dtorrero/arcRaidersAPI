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


def normalize_by_region(payload: Mapping[str, Any]) -> dict[str, list[Occurrence]]:
    """Flatten the payload for every known region (regions without a window are empty)."""
    return {region: normalize(payload, region) for region in REGIONS}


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


def next_hour_boundary(moment: datetime) -> datetime:
    """Return the next top-of-hour boundary strictly after ``moment``.

    Map conditions rotate on the (UTC) hour, so the viewer aligns its automatic
    refresh with this boundary instead of polling on a fixed interval.  The
    returned datetime keeps ``moment``'s tzinfo.
    """
    return moment.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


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





# ------------------------------------------------------------- weekly trials


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def epoch_seconds(value: Any) -> datetime | None:
    """Convert an epoch-seconds (or milliseconds) value to an aware UTC datetime."""
    number = _float_or_none(value)
    if number is None or number <= 0:
        return None
    if number > 10**11:  # milliseconds
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


@dataclass(frozen=True)
class Trial:
    """One weekly trial (a row in the Trials tab)."""

    id: str
    trial_id: str
    name: str
    type: str = ""
    multiplier: float | None = None
    milestones: tuple[int, ...] = ()
    image_url: str = ""
    guide_link: str = ""
    map_names: tuple[str, ...] = ()
    season: int | None = None
    week: int | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    state: str = "catalog"


@dataclass(frozen=True)
class TrialWeek:
    season: int | None
    week: int | None
    start: datetime | None
    end: datetime | None
    state: str
    trials: tuple[Trial, ...]

    @property
    def key(self) -> str:
        if self.season is not None and self.week is not None:
            return f"{self.season}-{self.week}"
        return self.state


@dataclass(frozen=True)
class TrialFeed:
    active: tuple[Trial, ...]
    upcoming: tuple[Trial, ...]
    weeks: tuple[TrialWeek, ...]
    active_window_end: datetime | None
    next_window_start: datetime | None
    by_id: Mapping[str, Trial]


def _parse_trial(
    item: Any,
    *,
    state: str,
    season: int | None = None,
    week: int | None = None,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> Trial | None:
    if not isinstance(item, Mapping):
        return None
    identifier = str(item.get("id") or item.get("trial_id") or "").strip()
    name = str(item.get("name") or "").strip()
    if not identifier or not name:
        return None
    milestones: tuple[int, ...] = ()
    raw_milestones = item.get("milestones")
    if isinstance(raw_milestones, (list, tuple)):
        milestones = tuple(
            int(value)
            for value in raw_milestones
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        )
    map_names: tuple[str, ...] = ()
    raw_maps = item.get("map_names")
    if isinstance(raw_maps, (list, tuple)):
        map_names = tuple(
            str(value).strip()
            for value in raw_maps
            if isinstance(value, str) and value.strip()
        )
    return Trial(
        id=identifier,
        trial_id=str(item.get("trial_id") or identifier),
        name=name,
        type=str(item.get("type") or "").strip(),
        multiplier=_float_or_none(item.get("multiplier")),
        milestones=milestones,
        image_url=str(item.get("image_url") or "").strip(),
        guide_link=str(item.get("guide_link") or "").strip(),
        map_names=map_names,
        season=season,
        week=week,
        window_start=window_start,
        window_end=window_end,
        state=state,
    )


def normalize_trials(payload: Mapping[str, Any]) -> TrialFeed:
    """Flatten the MetaForge weekly-trials payload into trials and weeks."""
    if not isinstance(payload, Mapping):
        raise ValueError("trials payload is not a mapping")
    raw_data = payload.get("data")
    raw_weeks = payload.get("weeks")
    if not isinstance(raw_data, list) and not isinstance(raw_weeks, list):
        raise ValueError("trials payload has neither 'data' nor 'weeks' list")

    weeks: list[TrialWeek] = []
    window_index: dict[int, tuple[int | None, int | None, datetime | None, datetime | None]] = {}
    if isinstance(raw_weeks, list):
        for raw_week in raw_weeks:
            if not isinstance(raw_week, Mapping):
                continue
            season = _int_or_none(raw_week.get("season"))
            week_number = _int_or_none(raw_week.get("week"))
            start = epoch_seconds(raw_week.get("start"))
            end = epoch_seconds(raw_week.get("end"))
            state = str(raw_week.get("state") or "upcoming").strip().lower()
            trials: list[Trial] = []
            raw_trials = raw_week.get("trials")
            if isinstance(raw_trials, list):
                for item in raw_trials:
                    trial = _parse_trial(
                        item,
                        state=state,
                        season=season,
                        week=week_number,
                        window_start=start,
                        window_end=end,
                    )
                    if trial is not None:
                        trials.append(trial)
            trials.sort(key=lambda trial: trial.name.casefold())
            weeks.append(
                TrialWeek(
                    season=season,
                    week=week_number,
                    start=start,
                    end=end,
                    state=state,
                    trials=tuple(trials),
                )
            )
            window_id = _int_or_none(raw_week.get("window_id"))
            if window_id is not None:
                window_index[window_id] = (season, week_number, start, end)
    weeks.sort(key=lambda week: week.start or datetime.max.replace(tzinfo=timezone.utc))

    active: list[Trial] = []
    upcoming: list[Trial] = []
    by_id: dict[str, Trial] = {}
    for week in weeks:
        for trial in week.trials:
            by_id.setdefault(trial.id, trial)
    if isinstance(raw_data, list):
        for item in raw_data:
            if not isinstance(item, Mapping):
                continue
            state = (
                "active"
                if item.get("is_active")
                else ("upcoming" if item.get("upcoming") else "catalog")
            )
            window_id = _int_or_none(item.get("window_id"))
            meta = window_index.get(window_id) if window_id is not None else None
            if meta is not None:
                season, week_number, start, end = meta
            else:
                season = week_number = None
                start = epoch_seconds(item.get("window_start"))
                end = epoch_seconds(item.get("window_end"))
            trial = _parse_trial(
                item,
                state=state,
                season=season,
                week=week_number,
                window_start=start,
                window_end=end,
            )
            if trial is None:
                continue
            if state == "active":
                active.append(trial)
            elif state == "upcoming":
                upcoming.append(trial)
            by_id[trial.id] = trial
    active.sort(key=lambda trial: trial.name.casefold())
    upcoming.sort(key=lambda trial: trial.name.casefold())
    return TrialFeed(
        active=tuple(active),
        upcoming=tuple(upcoming),
        weeks=tuple(weeks),
        active_window_end=epoch_seconds(payload.get("activeWindowEnd")),
        next_window_start=epoch_seconds(payload.get("nextWindowStart")),
        by_id=by_id,
    )


# ------------------------------------------------------ trial point progress


@dataclass(frozen=True)
class TrialProgress:
    """Progress of a stored score against a trial's milestone goals."""

    points: int
    milestones: tuple[int, ...]
    reached: tuple[int, ...]
    next_milestone: int | None
    remaining: int | None
    target: int | None
    fraction: float
    complete: bool


def trial_progress(points: int, milestones: Iterable[int]) -> TrialProgress:
    """Compute milestone progress for ``points`` against ``milestones``."""
    try:
        clean_points = max(0, int(points))
    except (TypeError, ValueError):
        clean_points = 0
    cleaned: set[int] = set()
    for value in milestones:
        if isinstance(value, bool):
            continue
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number > 0:
            cleaned.add(number)
    clean_milestones = tuple(sorted(cleaned))
    reached = tuple(value for value in clean_milestones if value <= clean_points)
    next_milestone = next(
        (value for value in clean_milestones if value > clean_points), None
    )
    remaining = next_milestone - clean_points if next_milestone is not None else None
    target = clean_milestones[-1] if clean_milestones else None
    fraction = (
        min(1.0, clean_points / target) if target is not None and target > 0 else 0.0
    )
    return TrialProgress(
        points=clean_points,
        milestones=clean_milestones,
        reached=reached,
        next_milestone=next_milestone,
        remaining=remaining,
        target=target,
        fraction=fraction,
        complete=bool(clean_milestones) and next_milestone is None,
    )


# ----------------------------------------------- trial <-> event plan links


def normalize_trial_rule(raw: Any) -> dict[str, str] | None:
    """Return a canonical ``{"map": …, "condition": …}`` rule, or ``None``.

    Empty strings mean "any"; a rule with neither a map nor a condition is
    invalid.
    """
    if not isinstance(raw, Mapping):
        return None
    map_name = str(raw.get("map") or "").strip()
    condition = str(raw.get("condition") or "").strip()
    if not map_name and not condition:
        return None
    return {"map": map_name, "condition": condition}


def _sort_trial_rules(rules: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    normalized = [
        rule for rule in (normalize_trial_rule(item) for item in rules) if rule is not None
    ]
    normalized.sort(key=lambda rule: (rule["map"].casefold(), rule["condition"].casefold()))
    return normalized


def rule_matches(rule: Mapping[str, Any], map_name: str, condition_name: str) -> bool:
    """Whether a map/condition pair satisfies ``rule`` (empty parts match any)."""
    normalized = normalize_trial_rule(rule)
    if normalized is None:
        return False
    if normalized["map"] and normalized["map"] != map_name:
        return False
    if normalized["condition"] and normalized["condition"] != condition_name:
        return False
    return True


def format_trial_rule(rule: Mapping[str, Any]) -> str:
    """Human-readable rule text, e.g. ``Spaceport + Snowblind``."""
    normalized = normalize_trial_rule(rule)
    if normalized is None:
        return ""
    map_name = normalized["map"]
    condition = normalized["condition"]
    if map_name and condition:
        return f"{map_name} + {condition}"
    if map_name:
        return f"{map_name} (map)"
    return f"{condition} (condition)"


def matching_occurrences(
    occurrences: Iterable[Occurrence],
    rules: Iterable[Mapping[str, Any]],
    now: datetime | None = None,
) -> list[Occurrence]:
    """Occurrences matching any of ``rules`` (optionally only those not ended)."""
    rule_list = [
        rule for rule in (normalize_trial_rule(item) for item in rules) if rule is not None
    ]
    if not rule_list:
        return []
    matched = [
        occ
        for occ in occurrences
        if (now is None or occ.end > now)
        and any(rule_matches(rule, occ.map_name, occ.condition_name) for rule in rule_list)
    ]
    matched.sort(key=sort_key)
    return matched


def _trial_snapshot(trial: Trial) -> dict[str, Any]:
    return {
        "trial_id": trial.trial_id,
        "name": trial.name,
        "image_url": trial.image_url,
        "events": [],
        "rules": [],
    }


def _update_trial_snapshot(entry: dict[str, Any], trial: Trial) -> None:
    entry["trial_id"] = trial.trial_id or entry.get("trial_id", "")
    entry["name"] = trial.name
    entry["image_url"] = trial.image_url


def _clone_trial_links(links: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    cloned: dict[str, dict[str, Any]] = {}
    if not isinstance(links, Mapping):
        return cloned
    for trial_id, entry in links.items():
        if not isinstance(trial_id, str) or not trial_id or not isinstance(entry, Mapping):
            continue
        events = entry.get("events")
        raw_rules = entry.get("rules")
        rules = _sort_trial_rules(raw_rules) if isinstance(raw_rules, (list, tuple)) else []
        deduped: list[dict[str, str]] = []
        for rule in rules:
            if rule not in deduped:
                deduped.append(rule)
        cloned[trial_id] = {
            "trial_id": str(entry.get("trial_id") or ""),
            "name": str(entry.get("name") or ""),
            "image_url": str(entry.get("image_url") or ""),
            "events": [str(key) for key in events] if isinstance(events, (list, tuple)) else [],
            "rules": deduped,
        }
    return cloned


def link_trial_event(
    links: Mapping[str, Any], trial: Trial, occurrence_key: str
) -> dict[str, dict[str, Any]]:
    """Return a copy of ``links`` with ``occurrence_key`` attached to ``trial``."""
    updated = _clone_trial_links(links)
    entry = updated.setdefault(trial.id, _trial_snapshot(trial))
    _update_trial_snapshot(entry, trial)
    if occurrence_key not in entry["events"]:
        entry["events"].append(occurrence_key)
        entry["events"] = sort_occurrence_keys(entry["events"])
    return updated


def unlink_trial_event(
    links: Mapping[str, Any], trial_id: str, occurrence_key: str
) -> dict[str, dict[str, Any]]:
    """Return a copy of ``links`` without ``occurrence_key`` on ``trial_id``."""
    updated = _clone_trial_links(links)
    entry = updated.get(trial_id)
    if entry is None:
        return updated
    entry["events"] = [key for key in entry["events"] if key != occurrence_key]
    if not entry["events"] and not entry["rules"]:
        updated.pop(trial_id, None)
    return updated


def set_occurrence_trials(
    links: Mapping[str, Any],
    occurrence_key: str,
    selected: Mapping[str, Mapping[str, str]],
) -> dict[str, dict[str, Any]]:
    """Replace which trials are attached to one occurrence.

    ``selected`` maps trial id -> {"name": ..., "image_url": ...} (plus an
    optional stable ``"trial_id"``) for the trials that should be linked to
    ``occurrence_key``; every other link of that occurrence is removed. Trials
    that still have condition rules keep their entry even without events.
    """
    updated = _clone_trial_links(links)
    for trial_id in list(updated):
        remaining = [key for key in updated[trial_id]["events"] if key != occurrence_key]
        updated[trial_id]["events"] = remaining
        if not remaining and not updated[trial_id]["rules"]:
            updated.pop(trial_id)
    for trial_id, meta in selected.items():
        if not isinstance(trial_id, str) or not trial_id:
            continue
        entry = updated.setdefault(
            trial_id,
            {"trial_id": "", "name": "", "image_url": "", "events": [], "rules": []},
        )
        entry["trial_id"] = str(meta.get("trial_id") or entry["trial_id"] or "")
        entry["name"] = str(meta.get("name") or entry["name"] or trial_id)
        entry["image_url"] = str(meta.get("image_url") or entry["image_url"] or "")
        if occurrence_key not in entry["events"]:
            entry["events"].append(occurrence_key)
            entry["events"] = sort_occurrence_keys(entry["events"])
    return updated


def trial_rules(links: Mapping[str, Any], trial_id: str) -> list[dict[str, str]]:
    """Condition rules assigned to ``trial_id``, sorted by map then condition."""
    entry = (links or {}).get(trial_id)
    if not isinstance(entry, Mapping):
        return []
    raw = entry.get("rules")
    if not isinstance(raw, (list, tuple)):
        return []
    rules: list[dict[str, str]] = []
    for item in _sort_trial_rules(raw):
        if item not in rules:
            rules.append(item)
    return rules


def add_trial_rule(
    links: Mapping[str, Any], trial: Trial, rule: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """Return a copy of ``links`` with ``rule`` assigned to ``trial``."""
    normalized = normalize_trial_rule(rule)
    if normalized is None:
        return _clone_trial_links(links)
    updated = _clone_trial_links(links)
    entry = updated.setdefault(trial.id, _trial_snapshot(trial))
    _update_trial_snapshot(entry, trial)
    if normalized not in entry["rules"]:
        entry["rules"] = _sort_trial_rules([*entry["rules"], normalized])
    return updated


def remove_trial_rule(
    links: Mapping[str, Any], trial_id: str, rule: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """Return a copy of ``links`` without ``rule`` on ``trial_id``."""
    normalized = normalize_trial_rule(rule)
    updated = _clone_trial_links(links)
    entry = updated.get(trial_id)
    if entry is None or normalized is None:
        return updated
    entry["rules"] = [item for item in entry["rules"] if item != normalized]
    if not entry["events"] and not entry["rules"]:
        updated.pop(trial_id, None)
    return updated


def unlink_trial_rule_matches(
    links: Mapping[str, Any], trial_id: str, occurrence_key: str
) -> dict[str, dict[str, Any]]:
    """Drop the rules of ``trial_id`` that match ``occurrence_key``'s map/condition."""
    updated = _clone_trial_links(links)
    entry = updated.get(trial_id)
    if entry is None:
        return updated
    try:
        map_name, condition, _start = split_occurrence_key(occurrence_key)
    except ValueError:
        return updated
    entry["rules"] = [
        rule
        for rule in entry["rules"]
        if not rule_matches(rule, map_name, condition)
    ]
    if not entry["events"] and not entry["rules"]:
        updated.pop(trial_id, None)
    return updated


def prune_ended_trial_events(
    links: Mapping[str, Any],
    occurrences: Iterable[Occurrence],
    now: datetime,
) -> tuple[dict[str, dict[str, Any]], int]:
    """Return a copy of ``links`` without events that have ended or left the feed.

    An attached occurrence counts as ended when it is no longer in ``occurrences``
    (left the rolling API window) or its ``end`` is not after ``now``. Trials left
    without any event are dropped from the links unless they still have condition
    rules. Returns the new links and the number of removed events.
    """
    by_key = {occurrence.key: occurrence for occurrence in occurrences}
    updated = _clone_trial_links(links)
    removed = 0
    for trial_id in list(updated):
        kept: list[str] = []
        for key in updated[trial_id]["events"]:
            occurrence = by_key.get(key)
            if occurrence is None or occurrence.end <= now:
                removed += 1
            else:
                kept.append(key)
        updated[trial_id]["events"] = kept
        if not kept and not updated[trial_id]["rules"]:
            updated.pop(trial_id)
    return updated, removed


def trial_events(links: Mapping[str, Any], trial_id: str) -> list[str]:
    """Occurrence keys planned for ``trial_id``, sorted chronologically."""
    entry = (links or {}).get(trial_id)
    if not isinstance(entry, Mapping):
        return []
    events = entry.get("events")
    if not isinstance(events, (list, tuple)):
        return []
    return sort_occurrence_keys([key for key in events if isinstance(key, str)])


def occurrence_explicit_trial_ids(
    links: Mapping[str, Any], occurrence_key: str
) -> list[str]:
    """Trial ids with ``occurrence_key`` explicitly linked as an event."""
    found: list[str] = []
    if not isinstance(links, Mapping):
        return found
    for trial_id, entry in links.items():
        if isinstance(entry, Mapping) and occurrence_key in (entry.get("events") or []):
            found.append(str(trial_id))
    return found


def occurrence_trial_ids(links: Mapping[str, Any], occurrence_key: str) -> list[str]:
    """Trial ids attached to ``occurrence_key`` (explicit links, then rule matches)."""
    found = occurrence_explicit_trial_ids(links, occurrence_key)
    for trial_id in occurrence_rule_trial_ids(links, occurrence_key):
        if trial_id not in found:
            found.append(trial_id)
    return found


def occurrence_rule_trial_ids(
    links: Mapping[str, Any], occurrence_key: str
) -> list[str]:
    """Trial ids whose condition rules match ``occurrence_key``'s map/condition."""
    found: list[str] = []
    if not isinstance(links, Mapping):
        return found
    try:
        map_name, condition, _start = split_occurrence_key(occurrence_key)
    except ValueError:
        return found
    for trial_id, entry in links.items():
        if not isinstance(entry, Mapping):
            continue
        raw_rules = entry.get("rules")
        if not isinstance(raw_rules, (list, tuple)):
            continue
        for item in raw_rules:
            rule = normalize_trial_rule(item)
            if rule is not None and rule_matches(rule, map_name, condition):
                found.append(str(trial_id))
                break
    return found


def inherit_trial_rules(
    links: Mapping[str, Any], feed: TrialFeed
) -> tuple[dict[str, dict[str, Any]], int]:
    """Carry condition rules over to returning trials.

    When a trial in an active or upcoming week has no rules of its own but an
    entry of an earlier week (same stable ``trial_id``) has rules, those rules
    move onto the current trial; the earlier entry keeps its events. Returns the
    updated links and the number of carried rules.
    """
    updated = _clone_trial_links(links)
    current: dict[str, Trial] = {}
    current_ids: set[str] = set()
    for trial in (*feed.active, *feed.upcoming):
        current.setdefault(trial.id, trial)
        current_ids.add(trial.id)
    for week in feed.weeks:
        if week.state not in ("active", "upcoming"):
            continue
        for trial in week.trials:
            current.setdefault(trial.id, trial)
            current_ids.add(trial.id)
    carried = 0
    for trial in current.values():
        if not trial.trial_id or trial_rules(updated, trial.id):
            continue
        donors = [
            donor_id
            for donor_id, entry in updated.items()
            if donor_id != trial.id
            and donor_id not in current_ids
            and isinstance(entry, Mapping)
            and str(entry.get("trial_id") or "") == trial.trial_id
            and entry.get("rules")
        ]
        if not donors:
            continue
        inherited: list[dict[str, str]] = []
        for donor_id in donors:
            donor = updated[donor_id]
            for rule in trial_rules(updated, donor_id):
                if rule not in inherited:
                    inherited.append(rule)
            donor["rules"] = []
            if not donor["events"]:
                updated.pop(donor_id, None)
        if not inherited:
            continue
        entry = updated.setdefault(trial.id, _trial_snapshot(trial))
        _update_trial_snapshot(entry, trial)
        entry["rules"] = _sort_trial_rules(inherited)
        carried += len(inherited)
    return updated, carried


def sort_occurrence_keys(keys: Iterable[str]) -> list[str]:
    """Sort occurrence keys by their start time (unparsable keys last)."""

    def sort_key(key: str) -> tuple:
        try:
            _, _, start = split_occurrence_key(key)
        except ValueError:
            return (1, 0.0, str(key))
        return (0, start.timestamp(), str(key))

    return sorted(keys, key=sort_key)
