"""Unit tests for arc_conditions.core (stdlib unittest only)."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

from arc_conditions import core

UTC = timezone.utc
NOW = datetime(2026, 12, 16, 3, 30, tzinfo=UTC)


def make_payload() -> dict:
    return {
        "conditions": [
            {
                "type": "minor",
                "conditionName": "Bird City",
                "mapDisplayName": "Buried City",
                "regions": {
                    "europe": {
                        "start": "2026-12-16T04:00:00.000Z",
                        "end": "2026-12-16T05:00:00.000Z",
                    },
                    "brazil": {
                        "start": "2026-12-16T02:00:00.000Z",
                        "end": "2026-12-16T03:00:00.000Z",
                    },
                },
                "iconUrl": "https://arcraiders.com/icons/map-conditions/bird-city.svg",
            },
            {
                "type": "major",
                "conditionName": "Snowblind",
                "mapDisplayName": "Pendola Pass",
                "regions": {
                    "europe": {
                        "start": "2026-12-16T03:00:00.000Z",
                        "end": "2026-12-16T05:00:00.000Z",
                    }
                },
            },
            "not a dict",
            {"type": "major", "conditionName": "Broken", "mapDisplayName": "X", "regions": None},
            {
                "type": "major",
                "conditionName": "Bad Times",
                "mapDisplayName": "X",
                "regions": {"europe": {"start": "nope", "end": "also-nope"}},
            },
            {
                "type": "major",
                "conditionName": "Reversed",
                "mapDisplayName": "X",
                "regions": {
                    "europe": {
                        "start": "2026-12-16T05:00:00.000Z",
                        "end": "2026-12-16T04:00:00.000Z",
                    }
                },
            },
            {
                "type": "huge",
                "conditionName": "Bad Kind",
                "mapDisplayName": "X",
                "regions": {
                    "europe": {
                        "start": "2026-12-16T06:00:00.000Z",
                        "end": "2026-12-16T07:00:00.000Z",
                    }
                },
            },
            {
                "type": "minor",
                "conditionName": "Bird City",
                "mapDisplayName": "Buried City",
                "regions": {
                    "europe": {
                        "start": "2026-12-16T04:00:00.000Z",
                        "end": "2026-12-16T05:00:00.000Z",
                    }
                },
            },
        ]
    }


def occ(
    map_name: str = "Pendola Pass",
    condition: str = "Snowblind",
    kind: str = "major",
    start: datetime | None = None,
    hours: float = 1.0,
    region: str = "europe",
) -> core.Occurrence:
    begin = start or NOW.replace(minute=0, second=0, microsecond=0)
    return core.Occurrence(
        map_name, condition, kind, region, begin, begin + timedelta(hours=hours)
    )


class NormalizeTests(unittest.TestCase):
    def test_parse_timestamp_variants(self):
        expected = datetime(2026, 12, 15, 19, 0, tzinfo=UTC)
        for raw in (
            "2026-12-15T19:00:00.000Z",
            "2026-12-15T19:00:00Z",
            "2026-12-15T20:00:00+01:00",
            "2026-12-15T19:00:00",
        ):
            with self.subTest(raw=raw):
                parsed = core.parse_timestamp(raw)
                self.assertEqual(parsed, expected)
                self.assertEqual(parsed.tzinfo, UTC)

    def test_normalize_filters_region_and_skips_bad_entries(self):
        result = core.normalize(make_payload(), "europe")
        self.assertEqual(
            [(item.condition_name, item.kind) for item in result],
            [("Snowblind", "major"), ("Bird City", "minor")],
        )
        self.assertTrue(all(item.region == "europe" for item in result))
        self.assertEqual(result[0].start, datetime(2026, 12, 16, 3, 0, tzinfo=UTC))
        self.assertEqual(result[0].end, datetime(2026, 12, 16, 5, 0, tzinfo=UTC))

    def test_normalize_uses_the_requested_regions_window(self):
        result = core.normalize(make_payload(), "brazil")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].condition_name, "Bird City")
        self.assertEqual(result[0].start, datetime(2026, 12, 16, 2, 0, tzinfo=UTC))
        self.assertEqual(result[0].region, "brazil")

    def test_normalize_empty_result_for_uncovered_region(self):
        self.assertEqual(core.normalize(make_payload(), "oceania"), [])

    def test_normalize_by_region_covers_every_region(self):
        by_region = core.normalize_by_region(make_payload())
        self.assertEqual(set(by_region), set(core.REGIONS))
        self.assertEqual(by_region["europe"], core.normalize(make_payload(), "europe"))
        self.assertEqual(by_region["brazil"], core.normalize(make_payload(), "brazil"))
        self.assertEqual(by_region["oceania"], [])
        with self.assertRaises(ValueError):
            core.normalize_by_region({"conditions": "nope"})

    def test_normalize_rejects_unknown_region_and_bad_payloads(self):
        with self.assertRaises(ValueError):
            core.normalize(make_payload(), "mars")
        with self.assertRaises(ValueError):
            core.normalize({}, "europe")
        with self.assertRaises(ValueError):
            core.normalize({"conditions": "nope"}, "europe")
        with self.assertRaises(ValueError):
            core.normalize([], "europe")  # type: ignore[arg-type]

    def test_available_maps_and_conditions_ordering(self):
        occurrences = [
            core.Occurrence("The Blue Gate", "Harvester", "minor", "europe", NOW, NOW + timedelta(hours=1)),
            core.Occurrence("Buried City", "Ceasefire", "major", "europe", NOW, NOW + timedelta(hours=1)),
            core.Occurrence("Buried City", "bird city", "minor", "europe", NOW, NOW + timedelta(hours=1)),
            core.Occurrence("Unknown Map", "Arc Frigate", "major", "europe", NOW, NOW + timedelta(hours=1)),
        ]
        self.assertEqual(
            core.available_maps(occurrences),
            ["Buried City", "The Blue Gate", "Unknown Map"],
        )
        self.assertEqual(
            core.available_conditions(occurrences),
            ["Arc Frigate", "bird city", "Ceasefire", "Harvester"],
        )

    def test_pair_key_and_status(self):
        item = occ()
        self.assertEqual(item.pair_key, "Pendola Pass::Snowblind")
        self.assertEqual(core.split_pair_key(item.pair_key), ("Pendola Pass", "Snowblind"))
        self.assertEqual(occ(start=NOW - timedelta(minutes=30)).status(NOW), "live")
        self.assertEqual(occ(start=NOW).status(NOW), "live")
        self.assertEqual(occ(start=NOW + timedelta(hours=1)).status(NOW), "upcoming")
        self.assertEqual(occ(start=NOW - timedelta(hours=2)).status(NOW), "ended")
        self.assertEqual(occ(start=NOW - timedelta(hours=1)).status(NOW), "ended")

    def test_occurrence_key_roundtrip(self):
        item = occ()
        self.assertEqual(item.key, "Pendola Pass::Snowblind::2026-12-16T03:00:00Z")
        map_name, condition, start = core.split_occurrence_key(item.key)
        self.assertEqual((map_name, condition), ("Pendola Pass", "Snowblind"))
        self.assertEqual(start, NOW.replace(minute=0, second=0, microsecond=0))
        self.assertEqual(start.tzinfo, UTC)
        self.assertTrue(core.is_occurrence_key(item.key))
        self.assertFalse(core.is_occurrence_key(item.pair_key))
        self.assertFalse(core.is_occurrence_key("Pendola Pass::Snowblind::not-a-date"))
        self.assertFalse(core.is_occurrence_key("::Missing::2026-12-16T03:00:00Z"))
        self.assertFalse(core.is_occurrence_key(""))
        self.assertFalse(core.is_occurrence_key(None))
        for bad in ("Pendola Pass::Snowblind", "a::b::2026-12-16T03:00:00Z::extra"):
            with self.assertRaises(ValueError):
                core.split_occurrence_key(bad)
        later = occ(start=NOW + timedelta(hours=1))
        self.assertNotEqual(item.key, later.key)
        self.assertEqual(
            core.occurrence_key("Pendola Pass", "Snowblind", start),
            item.key,
        )


class RegionGuessTests(unittest.TestCase):
    def test_region_for_tz(self):
        cases = {
            "Europe/London": "europe",
            "Europe/Berlin": "europe",
            "Atlantic/Canary": "europe",
            "Africa/Johannesburg": "europe",
            "UTC": "europe",
            "America/New_York": "north-america",
            "America/Los_Angeles": "north-america",
            "Pacific/Honolulu": "north-america",
            "America/Sao_Paulo": "brazil",
            "America/Manaus": "brazil",
            "America/Argentina/Buenos_Aires": "brazil",
            "Asia/Tokyo": "east-asia",
            "Asia/Singapore": "east-asia",
            "Australia/Sydney": "oceania",
            "Pacific/Auckland": "oceania",
        }
        for tz_name, expected in cases.items():
            with self.subTest(tz=tz_name):
                self.assertEqual(core.region_for_tz(tz_name), expected)
        self.assertIsNone(core.region_for_tz(""))
        self.assertIsNone(core.region_for_tz(None))
        self.assertIsNone(core.region_for_tz("Mars/Olympus"))

    def test_region_for_offset(self):
        self.assertEqual(core.region_for_offset(12), "oceania")
        self.assertEqual(core.region_for_offset(9.5), "oceania")
        self.assertEqual(core.region_for_offset(9), "east-asia")
        self.assertEqual(core.region_for_offset(4), "east-asia")
        self.assertEqual(core.region_for_offset(3.5), "europe")
        self.assertEqual(core.region_for_offset(0), "europe")
        self.assertEqual(core.region_for_offset(-1), "europe")
        self.assertEqual(core.region_for_offset(-2), "brazil")
        self.assertEqual(core.region_for_offset(-3), "brazil")
        self.assertEqual(core.region_for_offset(-5), "north-america")
        self.assertEqual(core.region_for_offset(-8), "north-america")

    def test_guess_region_prefers_timezone_then_offset(self):
        self.assertEqual(core.guess_region("Asia/Tokyo"), "east-asia")
        self.assertEqual(core.guess_region("Mars/Olympus", utc_offset_hours=10), "oceania")
        self.assertEqual(core.guess_region("", utc_offset_hours=-5), "north-america")
        self.assertIn(core.guess_region(), core.REGIONS)

    def test_system_timezone_name_sources(self):
        self.assertEqual(core.system_timezone_name({"TZ": "Asia/Tokyo"}), "Asia/Tokyo")
        self.assertEqual(core.system_timezone_name({"TZ": ":Europe/Paris"}), "Europe/Paris")
        self.assertIsNone(
            core.system_timezone_name(
                {},
                timezone_file="/nonexistent/timezone",
                localtime_path="/nonexistent/localtime",
            )
        )
        handle = tempfile.NamedTemporaryFile("w", suffix=".tz", delete=False)
        try:
            handle.write("America/Chicago\n")
            handle.close()
            found = core.system_timezone_name(
                {},
                timezone_file=handle.name,
                localtime_path="/nonexistent/localtime",
            )
        finally:
            os.unlink(handle.name)
        self.assertEqual(found, "America/Chicago")


class FiltersTests(unittest.TestCase):
    def setUp(self):
        self.snowblind = occ("Pendola Pass", "Snowblind", "major", NOW - timedelta(minutes=30))
        self.bird = occ("Buried City", "Bird City", "minor", NOW + timedelta(hours=1))
        self.ceasefire = occ("Spaceport", "Ceasefire", "major", NOW + timedelta(hours=5))
        self.harvester = occ("Dam Battlegrounds", "Harvester", "minor", NOW + timedelta(hours=20))
        self.night = occ("Riven Tides", "Night Raid", "major", NOW - timedelta(hours=3))
        self.occurrences = [
            self.snowblind,
            self.bird,
            self.ceasefire,
            self.harvester,
            self.night,
        ]

    @staticmethod
    def names(filtered):
        return [item.condition_name for item in filtered]

    def filter(self, filters, **kwargs):
        return core.apply_filters(self.occurrences, filters, NOW, **kwargs)

    def test_window_filters(self):
        def filtered(window):
            return self.filter(core.Filters(window=window))

        self.assertEqual(self.names(filtered("live")), ["Snowblind"])
        self.assertEqual(self.names(filtered("6h")), ["Snowblind", "Bird City", "Ceasefire"])
        self.assertEqual(self.names(filtered("12h")), ["Snowblind", "Bird City", "Ceasefire"])
        self.assertEqual(
            self.names(filtered("24h")),
            ["Snowblind", "Bird City", "Ceasefire", "Harvester"],
        )
        self.assertEqual(
            self.names(filtered("upcoming")),
            ["Snowblind", "Bird City", "Ceasefire", "Harvester"],
        )
        self.assertEqual(
            self.names(filtered("all")),
            ["Night Raid", "Snowblind", "Bird City", "Ceasefire", "Harvester"],
        )

    def test_map_and_condition_selection_semantics(self):
        only_pendola = self.filter(core.Filters(maps=("Pendola Pass",), window="all"))
        self.assertEqual(self.names(only_pendola), ["Snowblind"])
        self.assertEqual(self.filter(core.Filters(maps=(), window="all")), [])
        selected = self.filter(
            core.Filters(conditions=("Snowblind", "Night Raid"), window="all")
        )
        self.assertEqual(self.names(selected), ["Night Raid", "Snowblind"])
        self.assertEqual(self.filter(core.Filters(conditions=(), window="all")), [])

    def test_kind_and_search_filters(self):
        majors = self.filter(core.Filters(kind="major", window="all"))
        self.assertEqual(self.names(majors), ["Night Raid", "Snowblind", "Ceasefire"])
        minors = self.filter(core.Filters(kind="minor", window="all"))
        self.assertEqual(self.names(minors), ["Bird City", "Harvester"])

        def searched(query):
            return self.filter(core.Filters(window="all", search=query))

        self.assertEqual(self.names(searched("bird")), ["Bird City"])
        self.assertEqual(self.names(searched("  PENDOLA ")), ["Snowblind"])
        self.assertEqual(self.names(searched("cease")), ["Ceasefire"])
        self.assertEqual(searched("zzz"), [])

    def test_starred_and_note_filters(self):
        favorites = {self.snowblind.key}
        starred = self.filter(core.Filters(window="all", only_starred=True), favorites=favorites)
        self.assertEqual(self.names(starred), ["Snowblind"])

        blank_notes = {self.ceasefire.key: "   "}
        self.assertEqual(
            self.filter(core.Filters(window="all", has_note=True), notes=blank_notes), []
        )
        real_notes = {self.ceasefire.key: "farm this"}
        self.assertEqual(
            self.names(self.filter(core.Filters(window="all", has_note=True), notes=real_notes)),
            ["Ceasefire"],
        )

    def test_starred_and_note_filters_are_per_occurrence(self):
        repeat = occ("Pendola Pass", "Snowblind", "major", NOW + timedelta(hours=1))
        items = [self.snowblind, repeat]
        self.assertEqual(self.snowblind.pair_key, repeat.pair_key)
        self.assertNotEqual(self.snowblind.key, repeat.key)

        starred = core.apply_filters(
            items, core.Filters(window="all", only_starred=True), NOW,
            favorites={repeat.key},
        )
        self.assertEqual(starred, [repeat])

        noted = core.apply_filters(
            items, core.Filters(window="all", has_note=True), NOW,
            notes={self.snowblind.key: "only the first slot"},
        )
        self.assertEqual(noted, [self.snowblind])

        legacy = core.apply_filters(
            items, core.Filters(window="all", only_starred=True), NOW,
            favorites={self.snowblind.pair_key},
        )
        self.assertEqual(legacy, [])

    def test_combined_filters(self):
        filtered = self.filter(
            core.Filters(
                kind="minor",
                window="6h",
                maps=("Buried City", "Dam Battlegrounds"),
            )
        )
        self.assertEqual(self.names(filtered), ["Bird City"])

    def test_filters_dict_roundtrip(self):
        original = core.Filters(
            maps=("Buried City",),
            conditions=("Snowblind",),
            kind="major",
            window="24h",
            search="snow",
            only_starred=True,
            has_note=True,
        )
        self.assertEqual(core.Filters.from_dict(original.to_dict()), original)
        self.assertEqual(core.Filters.from_dict(core.Filters(maps=()).to_dict()).maps, ())
        self.assertIsNone(core.Filters().maps)

    def test_filters_from_dict_tolerates_garbage(self):
        self.assertEqual(core.Filters.from_dict(None), core.Filters())
        self.assertEqual(core.Filters.from_dict("nope"), core.Filters())
        self.assertEqual(core.Filters.from_dict([1, 2]), core.Filters())
        parsed = core.Filters.from_dict(
            {
                "maps": "bad",
                "conditions": [1, "A", None],
                "kind": "huge",
                "window": "forever",
                "search": 5,
                "only_starred": 1,
                "has_note": 0,
            }
        )
        self.assertIsNone(parsed.maps)
        self.assertEqual(parsed.conditions, ("A",))
        self.assertEqual(parsed.kind, "all")
        self.assertEqual(parsed.window, "upcoming")
        self.assertEqual(parsed.search, "")
        self.assertTrue(parsed.only_starred)
        self.assertFalse(parsed.has_note)


class GroupingAndFormattingTests(unittest.TestCase):
    def test_group_slots_merges_same_start_and_takes_latest_end(self):
        first = occ("Pendola Pass", "Snowblind", "major", NOW, 1.0)
        second = occ("The Blue Gate", "Ceasefire", "major", NOW, 2.0)
        third = occ("Buried City", "Bird City", "minor", NOW + timedelta(hours=1), 1.0)
        slots = core.group_slots([third, second, first])
        self.assertEqual([slot.start for slot in slots], [NOW, NOW + timedelta(hours=1)])
        self.assertEqual(slots[0].end, NOW + timedelta(hours=2))
        self.assertEqual(len(slots[0].items), 2)
        self.assertEqual(
            [item.map_name for item in slots[0].items], ["Pendola Pass", "The Blue Gate"]
        )
        self.assertEqual(slots[0].status(NOW), "live")
        self.assertEqual(slots[1].status(NOW), "upcoming")
        ended = core.Slot(NOW, NOW + timedelta(hours=1), (first,))
        self.assertEqual(ended.status(NOW + timedelta(hours=1)), "ended")
        self.assertEqual(core.group_slots([]), [])

    def test_group_days_uses_given_timezone(self):
        slots = core.group_slots(
            [
                occ(start=datetime(2026, 12, 16, 23, 0, tzinfo=UTC)),
                occ(start=datetime(2026, 12, 17, 1, 0, tzinfo=UTC)),
            ]
        )
        utc_days = core.group_days(slots, timezone.utc)
        self.assertEqual(
            [day for day, _ in utc_days], [date(2026, 12, 16), date(2026, 12, 17)]
        )
        self.assertEqual(len(utc_days[0][1]), 1)
        berlin_days = core.group_days(slots, timezone(timedelta(hours=1)))
        self.assertEqual([day for day, _ in berlin_days], [date(2026, 12, 17)])
        self.assertEqual(len(berlin_days[0][1]), 2)

    def test_format_helpers(self):
        self.assertEqual(core.format_countdown(timedelta(seconds=30)), "<1m")
        self.assertEqual(core.format_countdown(timedelta(minutes=12, seconds=59)), "12m")
        self.assertEqual(core.format_countdown(timedelta(hours=1, minutes=5)), "1h 05m")
        self.assertEqual(core.format_countdown(timedelta(days=2, hours=4)), "2d 4h")
        self.assertEqual(core.format_countdown(timedelta(0)), "now")
        self.assertEqual(core.format_countdown(timedelta(seconds=-5)), "now")

        start = datetime(2026, 12, 16, 19, 0, tzinfo=UTC)
        self.assertEqual(
            core.format_time_range(start, start + timedelta(hours=1), UTC), "19:00–20:00"
        )
        self.assertEqual(
            core.format_time_range(start, start + timedelta(hours=7), UTC),
            "19:00–Thu 02:00",
        )
        label = core.format_day_label(date(2026, 12, 16))
        self.assertIn("16", label)
        self.assertEqual(len(label.split()), 3)

    def test_next_hour_boundary(self):
        mid_hour = datetime(2026, 12, 16, 13, 37, 12, 500000, tzinfo=UTC)
        self.assertEqual(
            core.next_hour_boundary(mid_hour), datetime(2026, 12, 16, 14, 0, tzinfo=UTC)
        )
        one_second_before = datetime(2026, 12, 16, 13, 59, 59, tzinfo=UTC)
        self.assertEqual(
            core.next_hour_boundary(one_second_before),
            datetime(2026, 12, 16, 14, 0, tzinfo=UTC),
        )
        exact_boundary = datetime(2026, 12, 16, 14, 0, tzinfo=UTC)
        self.assertEqual(
            core.next_hour_boundary(exact_boundary),
            datetime(2026, 12, 16, 15, 0, tzinfo=UTC),
        )
        last_second = datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC)
        self.assertEqual(
            core.next_hour_boundary(last_second), datetime(2026, 12, 17, 0, 0, tzinfo=UTC)
        )
        self.assertEqual(
            core.next_hour_boundary(mid_hour).utcoffset(), timedelta(0)
        )

    def test_countdown_text_and_progress(self):
        live = occ(start=NOW - timedelta(minutes=15), hours=1)
        self.assertEqual(core.countdown_text(live, NOW), "ends in 45m")
        upcoming = occ(start=NOW + timedelta(hours=2))
        self.assertEqual(core.countdown_text(upcoming, NOW), "starts in 2h 00m")
        ended = occ(start=NOW - timedelta(hours=2))
        self.assertEqual(core.countdown_text(ended, NOW), "ended 1h 00m ago")
        self.assertAlmostEqual(core.progress_fraction(live, NOW), 0.25)
        self.assertEqual(core.progress_fraction(live, NOW - timedelta(hours=5)), 0.0)
        self.assertEqual(core.progress_fraction(live, NOW + timedelta(hours=5)), 1.0)
        live_slot = core.group_slots([live])[0]
        self.assertEqual(core.slot_countdown_text(live_slot, NOW), "ends in 45m")
        upcoming_slot = core.group_slots([upcoming])[0]
        self.assertEqual(core.slot_countdown_text(upcoming_slot, NOW), "in 2h 00m")
        ended_slot = core.group_slots([ended])[0]
        self.assertEqual(core.slot_countdown_text(ended_slot, NOW), "ended 1h 00m ago")


class LookupHelperTests(unittest.TestCase):
    def test_find_occurrence_and_next_starting_after(self):
        live = occ("Pendola Pass", "Snowblind", "major", NOW - timedelta(minutes=10))
        later = occ("Pendola Pass", "Snowblind", "major", NOW + timedelta(hours=3))
        other = occ("Buried City", "Bird City", "minor", NOW + timedelta(hours=1))
        ended = occ("Pendola Pass", "Snowblind", "major", NOW - timedelta(hours=4))
        items = [ended, later, live, other]
        self.assertEqual(core.find_occurrence(items, live.key), live)
        self.assertEqual(core.find_occurrence(items, later.key), later)
        self.assertEqual(core.find_occurrence(items, ended.key), ended)
        self.assertIsNone(core.find_occurrence([ended, other], live.key))
        self.assertIsNone(core.find_occurrence([], live.key))
        self.assertEqual(
            core.next_starting_after([live, later, other], "Pendola Pass", NOW), later
        )
        self.assertIsNone(core.next_starting_after([other], "Pendola Pass", NOW))

    def test_data_horizon(self):
        self.assertIsNone(core.data_horizon([]))
        early = occ(start=NOW, hours=1)
        late = occ(start=NOW + timedelta(hours=5), hours=2)
        self.assertEqual(core.data_horizon([early, late]), NOW + timedelta(hours=7))
        self.assertEqual(core.data_horizon([early]), early.end)

    def test_label_tables_cover_all_values(self):
        for region in core.REGIONS:
            self.assertIn(region, core.REGION_LABELS)
        for kind in core.KINDS:
            self.assertIn(kind, core.KIND_LABELS)
        for window in core.WINDOW_LABELS:
            self.assertIn(window, ("live", "6h", "12h", "24h", "upcoming", "all"))
        self.assertEqual(set(core.WINDOW_SPANS), {"6h", "12h", "24h"})


class WindowAndExplanationTests(unittest.TestCase):
    def setUp(self):
        self.live = occ("Pendola Pass", "Snowblind", "major", NOW - timedelta(minutes=30))
        self.soon = occ("Buried City", "Bird City", "minor", NOW + timedelta(hours=1))
        self.later = occ("Pendola Pass", "Ceasefire", "major", NOW + timedelta(hours=9))
        self.ended = occ("Riven Tides", "Night Raid", "major", NOW - timedelta(hours=3))
        self.items = [self.live, self.soon, self.later, self.ended]

    def test_matches_window(self):
        self.assertTrue(core.matches_window(self.live, "live", NOW))
        self.assertFalse(core.matches_window(self.soon, "live", NOW))
        self.assertFalse(core.matches_window(self.ended, "live", NOW))
        self.assertTrue(core.matches_window(self.live, "upcoming", NOW))
        self.assertFalse(core.matches_window(self.ended, "upcoming", NOW))
        self.assertTrue(core.matches_window(self.soon, "6h", NOW))
        self.assertFalse(core.matches_window(self.later, "6h", NOW))
        self.assertTrue(core.matches_window(self.later, "12h", NOW))
        self.assertFalse(core.matches_window(self.ended, "24h", NOW))
        self.assertTrue(core.matches_window(self.ended, "all", NOW))
        self.assertTrue(core.matches_window(self.ended, "unknown-window", NOW))

    def test_describe_filters(self):
        self.assertEqual(
            core.describe_filters(core.Filters()),
            "Window: All upcoming · Maps: all · Conditions: all",
        )
        detailed = core.describe_filters(
            core.Filters(
                maps=("Pendola Pass",),
                conditions=("Ceasefire",),
                kind="major",
                window="6h",
                search=" snow ",
                only_starred=True,
                has_note=True,
            ),
            map_count=7,
            condition_count=17,
        )
        self.assertEqual(
            detailed,
            "Window: Next 6 h · Maps: Pendola Pass · Conditions: Ceasefire · "
            "Type: Major · Search: “snow” · Only starred ★ · Has note ✎",
        )
        counted = core.describe_filters(
            core.Filters(maps=tuple("ABCDEFGH"), conditions=tuple("ABCDEFG")),
            map_count=8,
            condition_count=17,
        )
        self.assertIn("Maps: 8/8", counted)
        self.assertIn("Conditions: 7/17", counted)
        empty = core.describe_filters(core.Filters(maps=(), conditions=()))
        self.assertIn("Maps: none", empty)
        self.assertIn("Conditions: none", empty)

    def test_explain_empty_unselected_groups(self):
        no_maps = core.explain_empty(self.items, core.Filters(maps=()), NOW)
        self.assertIn("No maps selected", no_maps.text)
        self.assertFalse(no_maps.suggest_all_upcoming)
        no_conds = core.explain_empty(self.items, core.Filters(conditions=()), NOW)
        self.assertIn("No conditions selected", no_conds.text)
        self.assertFalse(no_conds.suggest_all_upcoming)

    def test_explain_empty_time_window(self):
        filters = core.Filters(
            maps=("Pendola Pass",), conditions=("Ceasefire",), window="6h"
        )
        explanation = core.explain_empty(self.items, filters, NOW)
        self.assertIn("falls outside the “Next 6 h” time window", explanation.text)
        self.assertTrue(explanation.text.startswith("1 occurrence matches"))
        self.assertTrue(explanation.suggest_all_upcoming)

        live_only = core.Filters(window="live", maps=("Pendola Pass",), conditions=("Ceasefire",))
        live_explanation = core.explain_empty(self.items, live_only, NOW)
        self.assertIn("outside the “Live now” time window", live_explanation.text)
        self.assertTrue(live_explanation.suggest_all_upcoming)

        many = core.explain_empty(
            self.items,
            core.Filters(window="live", conditions=("Bird City", "Ceasefire")),
            NOW,
        )
        self.assertEqual(
            many.text,
            "2 occurrences match your other filters but fall outside the “Live now” time window.",
        )

    def test_explain_empty_kind_search_starred_note(self):
        kind = core.explain_empty(
            self.items, core.Filters(conditions=("Snowblind",), kind="minor"), NOW
        )
        self.assertIn("none are “minor” conditions", kind.text)

        search = core.explain_empty(self.items, core.Filters(search="zzz"), NOW)
        self.assertIn("search “zzz”", search.text)

        starred = core.explain_empty(
            self.items, core.Filters(only_starred=True), NOW, favorites=()
        )
        self.assertIn("none are starred", starred.text)

        noted = core.explain_empty(self.items, core.Filters(has_note=True), NOW, notes={})
        self.assertIn("none have a note", noted.text)

    def test_explain_empty_fallback(self):
        filters = core.Filters(maps=("Pendola Pass",), conditions=("Bird City",))
        fallback = core.explain_empty(self.items, filters, NOW)
        self.assertEqual(fallback.text, "Nothing matches the current filters.")
        self.assertFalse(fallback.suggest_all_upcoming)
        all_window = core.Filters(
            maps=("Pendola Pass",), conditions=("Bird City",), window="all"
        )
        self.assertEqual(
            core.explain_empty(self.items, all_window, NOW).text,
            "Nothing matches the current filters.",
        )


def make_trials_payload() -> dict:
    active_one = {
        "id": "weekly-trial:hair:337:388774158",
        "trial_id": "hair",
        "name": "Damage ARC using Hairpin",
        "image_url": "https://static.example/hairpin.webp",
        "guide_link": "https://metaforge.app/arc-raiders/damage-arc-using-hairpin",
        "type": "Damage",
        "multiplier": 5,
        "milestones": [1000, 2000, 3000],
        "map_names": ["Spaceport"],
        "is_active": True,
        "upcoming": False,
        "window_id": 388774158,
        "window_start": 1797336000,
        "window_end": 1797933600,
    }
    active_two = {
        "id": "weekly-trial:bastion:737:388774158",
        "trial_id": "bastion",
        "name": "Deal Damage to ARC while riding a Bastion",
        "image_url": "https://static.example/bastion.webp",
        "type": "DamageWhileStandingOnArc",
        "multiplier": 3,
        "milestones": [1000, 2000, 3000],
        "is_active": True,
        "upcoming": False,
        "window_id": 388774158,
        "window_start": 1797336000,
        "window_end": 1797933600,
    }
    upcoming_one = {
        "id": "weekly-trial:anvil:161:939258325",
        "trial_id": "anvil",
        "name": "Damage ARC using Anvil",
        "image_url": "https://static.example/anvil.webp",
        "type": "Damage",
        "multiplier": 3,
        "milestones": [1000, 2000, 3000],
        "is_active": False,
        "upcoming": True,
        "window_id": 939258325,
        "window_start": 1797940800,
        "window_end": 1798538400,
    }
    catalog = {
        "id": "weekly-trial:catalog",
        "trial_id": "catalog",
        "name": "Catalog Trial",
        "image_url": "",
        "is_active": False,
        "upcoming": False,
    }
    return {
        "activeWindowEnd": 1797933600,
        "nextWindowStart": 1797940800,
        "currentSeason": 6,
        "weeks": [
            {
                "window_id": 111,
                "season": 6,
                "week": 10,
                "start": 1796721600,
                "end": 1797336000,
                "state": "past",
                "projected": False,
                "trials": [
                    {
                        "id": "weekly-trial:old:1:111",
                        "trial_id": "old",
                        "name": "Old Trial",
                        "image_url": "https://static.example/old.webp",
                    }
                ],
            },
            {
                "window_id": 388774158,
                "season": 6,
                "week": 11,
                "start": 1797336000,
                "end": 1797933600,
                "state": "active",
                "projected": False,
                "trials": [
                    {
                        "id": active_one["id"],
                        "trial_id": "hair",
                        "name": active_one["name"],
                        "image_url": active_one["image_url"],
                        "guide_link": active_one["guide_link"],
                        "type": "Damage",
                        "multiplier": 5,
                        "milestones": [1000, 2000, 3000],
                        "map_names": ["Spaceport"],
                    },
                    {
                        "id": active_two["id"],
                        "trial_id": "bastion",
                        "name": active_two["name"],
                        "image_url": active_two["image_url"],
                        "type": "DamageWhileStandingOnArc",
                        "multiplier": 3,
                        "milestones": [1000, 2000, 3000],
                    },
                ],
            },
            {
                "window_id": 939258325,
                "season": 6,
                "week": 12,
                "start": 1797940800,
                "end": 1798538400,
                "state": "upcoming",
                "projected": False,
                "trials": [
                    {
                        "id": upcoming_one["id"],
                        "trial_id": "anvil",
                        "name": upcoming_one["name"],
                        "image_url": upcoming_one["image_url"],
                        "type": "Damage",
                        "multiplier": 3,
                        "milestones": [1000, 2000, 3000],
                    }
                ],
            },
        ],
        "data": [active_one, active_two, upcoming_one, catalog, "not a dict"],
    }


class TrialsTests(unittest.TestCase):
    def setUp(self):
        self.feed = core.normalize_trials(make_trials_payload())

    def test_epoch_seconds(self):
        expected = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
        self.assertEqual(core.epoch_seconds(1797933600), expected)
        self.assertEqual(core.epoch_seconds(1797933600000), expected)
        self.assertIsNone(core.epoch_seconds(None))
        self.assertIsNone(core.epoch_seconds("nope"))
        self.assertIsNone(core.epoch_seconds(0))
        self.assertIsNone(core.epoch_seconds(-5))

    def test_normalize_trials_active_upcoming_and_fields(self):
        self.assertEqual(
            [trial.name for trial in self.feed.active],
            ["Damage ARC using Hairpin", "Deal Damage to ARC while riding a Bastion"],
        )
        self.assertEqual([trial.name for trial in self.feed.upcoming], ["Damage ARC using Anvil"])
        self.assertEqual(self.feed.active_window_end, datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
        self.assertEqual(self.feed.next_window_start, datetime(2026, 12, 22, 12, 0, tzinfo=UTC))
        hairpin = next(trial for trial in self.feed.active if trial.trial_id == "hair")
        self.assertEqual(hairpin.id, "weekly-trial:hair:337:388774158")
        self.assertEqual(hairpin.type, "Damage")
        self.assertAlmostEqual(hairpin.multiplier, 5.0)
        self.assertEqual(hairpin.milestones, (1000, 2000, 3000))
        self.assertEqual(hairpin.map_names, ("Spaceport",))
        self.assertEqual(hairpin.image_url, "https://static.example/hairpin.webp")
        self.assertEqual(
            hairpin.guide_link, "https://metaforge.app/arc-raiders/damage-arc-using-hairpin"
        )
        self.assertEqual((hairpin.season, hairpin.week), (6, 11))
        self.assertEqual(hairpin.window_start, datetime(2026, 12, 15, 12, 0, tzinfo=UTC))
        self.assertEqual(hairpin.window_end, datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
        self.assertEqual(hairpin.state, "active")

    def test_normalize_trials_weeks_and_lookup(self):
        self.assertEqual(
            [(week.season, week.week, week.state) for week in self.feed.weeks],
            [(6, 10, "past"), (6, 11, "active"), (6, 12, "upcoming")],
        )
        self.assertEqual([week.key for week in self.feed.weeks], ["6-10", "6-11", "6-12"])
        self.assertEqual(len(self.feed.weeks[1].trials), 2)
        self.assertIn("weekly-trial:old:1:111", self.feed.by_id)
        self.assertIn("weekly-trial:anvil:161:939258325", self.feed.by_id)
        self.assertIn("weekly-trial:catalog", self.feed.by_id)
        self.assertNotIn("weekly-trial:catalog", [trial.id for trial in self.feed.active])

    def test_normalize_trials_rejects_bad_payloads(self):
        with self.assertRaises(ValueError):
            core.normalize_trials({})
        with self.assertRaises(ValueError):
            core.normalize_trials([])  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            core.normalize_trials({"data": {}, "weeks": "nope"})
        self.assertEqual(core.normalize_trials({"weeks": []}).active, ())


class TrialLinkTests(unittest.TestCase):
    def setUp(self):
        feed = core.normalize_trials(make_trials_payload())
        self.hairpin = next(trial for trial in feed.active if trial.trial_id == "hair")
        self.bastion = next(trial for trial in feed.active if trial.trial_id == "bastion")
        self.early = occ("Pendola Pass", "Snowblind", "major", NOW)
        self.later = occ("Buried City", "Bird City", "minor", NOW + timedelta(hours=2))

    def test_link_unlink_and_lookup(self):
        links: dict = {}
        links = core.link_trial_event(links, self.hairpin, self.later.key)
        links = core.link_trial_event(links, self.hairpin, self.early.key)
        links = core.link_trial_event(links, self.hairpin, self.early.key)
        self.assertEqual(list(links), [self.hairpin.id])
        self.assertEqual(links[self.hairpin.id]["name"], self.hairpin.name)
        self.assertEqual(links[self.hairpin.id]["image_url"], self.hairpin.image_url)
        self.assertEqual(links[self.hairpin.id]["events"], [self.early.key, self.later.key])
        self.assertEqual(core.trial_events(links, self.hairpin.id), [self.early.key, self.later.key])
        self.assertEqual(core.occurrence_trial_ids(links, self.early.key), [self.hairpin.id])
        self.assertEqual(core.occurrence_trial_ids(links, "unknown"), [])

        links = core.link_trial_event(links, self.bastion, self.early.key)
        self.assertEqual(
            sorted(core.occurrence_trial_ids(links, self.early.key)),
            sorted([self.hairpin.id, self.bastion.id]),
        )
        links = core.unlink_trial_event(links, self.hairpin.id, self.early.key)
        self.assertEqual(core.trial_events(links, self.hairpin.id), [self.later.key])
        links = core.unlink_trial_event(links, self.hairpin.id, self.later.key)
        self.assertNotIn(self.hairpin.id, links)
        self.assertNotIn("missing", core.unlink_trial_event(links, "missing", self.early.key))

    def test_set_occurrence_trials_replaces_selection(self):
        links = core.link_trial_event({}, self.hairpin, self.later.key)
        links = core.set_occurrence_trials(
            links,
            self.early.key,
            {self.bastion.id: {"name": self.bastion.name, "image_url": self.bastion.image_url}},
        )
        self.assertEqual(core.occurrence_trial_ids(links, self.early.key), [self.bastion.id])
        self.assertEqual(core.trial_events(links, self.hairpin.id), [self.later.key])
        links = core.set_occurrence_trials(
            links,
            self.early.key,
            {self.hairpin.id: {"name": "Renamed", "image_url": "https://static.example/new.webp"}},
        )
        self.assertEqual(core.occurrence_trial_ids(links, self.early.key), [self.hairpin.id])
        self.assertEqual(core.trial_events(links, self.bastion.id), [])
        self.assertNotIn(self.bastion.id, links)
        self.assertEqual(links[self.hairpin.id]["name"], "Renamed")
        self.assertEqual(links[self.hairpin.id]["image_url"], "https://static.example/new.webp")
        self.assertEqual(core.trial_events(links, self.hairpin.id), [self.early.key, self.later.key])
        links = core.set_occurrence_trials(links, self.later.key, {})
        links = core.set_occurrence_trials(links, self.early.key, {})
        self.assertEqual(links, {})

    def test_prune_ended_trial_events(self):
        feed = core.normalize_trials(make_trials_payload())
        hairpin = next(trial for trial in feed.active if trial.trial_id == "hair")
        bastion = next(trial for trial in feed.active if trial.trial_id == "bastion")
        live = occ("Pendola Pass", "Snowblind", "major", NOW)
        upcoming = occ("Buried City", "Bird City", "minor", NOW + timedelta(hours=2))
        ended = occ("Riven Tides", "Night Raid", "major", NOW - timedelta(hours=2))
        missing_key = "Spaceport::Ceasefire::2026-12-16T01:00:00Z"

        links: dict = {}
        links = core.link_trial_event(links, hairpin, live.key)
        links = core.link_trial_event(links, hairpin, upcoming.key)
        links = core.link_trial_event(links, hairpin, ended.key)
        links = core.link_trial_event(links, hairpin, missing_key)
        links = core.link_trial_event(links, bastion, ended.key)
        original = {key: list(value["events"]) for key, value in links.items()}

        pruned, removed = core.prune_ended_trial_events(
            links, [live, upcoming, ended], NOW
        )
        self.assertEqual(removed, 3)
        self.assertEqual(core.trial_events(pruned, hairpin.id), [live.key, upcoming.key])
        self.assertNotIn(bastion.id, pruned)
        self.assertEqual(
            {key: list(value["events"]) for key, value in links.items()}, original
        )
        self.assertEqual(core.prune_ended_trial_events({}, [], NOW), ({}, 0))
        everything_ended, removed_all = core.prune_ended_trial_events(
            links, [live, upcoming, ended], NOW + timedelta(days=3)
        )
        self.assertEqual(removed_all, 5)
        self.assertEqual(everything_ended, {})

    def test_sort_occurrence_keys_and_edge_cases(self):
        keys = [self.later.key, "garbage", self.early.key]
        self.assertEqual(
            core.sort_occurrence_keys(keys), [self.early.key, self.later.key, "garbage"]
        )
        self.assertEqual(core.trial_events({}, "missing"), [])
        self.assertEqual(core.trial_events({"t": {"events": "bad"}}, "t"), [])
        self.assertEqual(core.occurrence_trial_ids({}, self.early.key), [])

    def test_trial_rule_normalization_matching_and_formatting(self):
        self.assertEqual(
            core.normalize_trial_rule({"map": " Spaceport ", "condition": ""}),
            {"map": "Spaceport", "condition": ""},
        )
        self.assertEqual(
            core.normalize_trial_rule({"condition": "Snowblind"}),
            {"map": "", "condition": "Snowblind"},
        )
        self.assertIsNone(core.normalize_trial_rule({}))
        self.assertIsNone(core.normalize_trial_rule({"map": "  ", "condition": ""}))
        self.assertIsNone(core.normalize_trial_rule("Spaceport"))
        self.assertTrue(core.rule_matches({"map": "Spaceport"}, "Spaceport", "Snowblind"))
        self.assertFalse(
            core.rule_matches({"map": "Spaceport"}, "Buried City", "Snowblind")
        )
        self.assertTrue(
            core.rule_matches({"condition": "Snowblind"}, "Anywhere", "Snowblind")
        )
        both = {"map": "Spaceport", "condition": "Snowblind"}
        self.assertTrue(core.rule_matches(both, "Spaceport", "Snowblind"))
        self.assertFalse(core.rule_matches(both, "Spaceport", "Ceasefire"))
        self.assertFalse(core.rule_matches(both, "Buried City", "Snowblind"))
        self.assertFalse(core.rule_matches({}, "Spaceport", "Snowblind"))
        self.assertEqual(core.format_trial_rule({"map": "Spaceport"}), "Spaceport (map)")
        self.assertEqual(
            core.format_trial_rule({"condition": "Snowblind"}), "Snowblind (condition)"
        )
        self.assertEqual(core.format_trial_rule(both), "Spaceport + Snowblind")
        self.assertEqual(core.format_trial_rule({}), "")

    def test_rules_auto_attach_matching_occurrences(self):
        links = core.add_trial_rule({}, self.hairpin, {"condition": "Snowblind"})
        self.assertEqual(
            core.trial_rules(links, self.hairpin.id),
            [{"map": "", "condition": "Snowblind"}],
        )
        self.assertEqual(links[self.hairpin.id]["trial_id"], self.hairpin.trial_id)
        self.assertEqual(links[self.hairpin.id]["events"], [])
        self.assertEqual(core.occurrence_trial_ids(links, self.early.key), [self.hairpin.id])
        unrelated = occ("Riven Tides", "Night Raid", "major", NOW)
        self.assertEqual(core.occurrence_trial_ids(links, unrelated.key), [])
        self.assertEqual(core.occurrence_rule_trial_ids(links, self.early.key), [self.hairpin.id])
        self.assertEqual(core.occurrence_explicit_trial_ids(links, self.early.key), [])
        links = core.add_trial_rule(links, self.bastion, {"map": "Buried City"})
        self.assertEqual(core.occurrence_trial_ids(links, self.later.key), [self.bastion.id])
        # explicit links come first and a trial is only listed once
        links = core.link_trial_event(links, self.hairpin, self.later.key)
        links = core.add_trial_rule(links, self.bastion, {"condition": "Bird City"})
        self.assertEqual(
            core.occurrence_trial_ids(links, self.later.key),
            [self.hairpin.id, self.bastion.id],
        )
        self.assertEqual(
            core.occurrence_explicit_trial_ids(links, self.later.key), [self.hairpin.id]
        )
        self.assertEqual(core.occurrence_trial_ids(links, "garbage"), [])

    def test_add_remove_and_unlink_rule_helpers(self):
        links = core.add_trial_rule(
            {}, self.hairpin, {"map": "Spaceport", "condition": "Night Raid"}
        )
        links = core.add_trial_rule(links, self.hairpin, {"condition": "Snowblind"})
        links = core.add_trial_rule(links, self.hairpin, {"map": "Spaceport"})
        links = core.add_trial_rule(links, self.hairpin, {"map": "Spaceport"})
        self.assertEqual(
            core.trial_rules(links, self.hairpin.id),
            [
                {"map": "", "condition": "Snowblind"},
                {"map": "Spaceport", "condition": ""},
                {"map": "Spaceport", "condition": "Night Raid"},
            ],
        )
        unchanged = core.add_trial_rule(links, self.hairpin, {"map": " "})
        self.assertEqual(
            core.trial_rules(unchanged, self.hairpin.id),
            core.trial_rules(links, self.hairpin.id),
        )
        links = core.remove_trial_rule(links, self.hairpin.id, {"map": "Spaceport"})
        self.assertEqual(
            core.trial_rules(links, self.hairpin.id),
            [
                {"map": "", "condition": "Snowblind"},
                {"map": "Spaceport", "condition": "Night Raid"},
            ],
        )
        links = core.remove_trial_rule(links, "missing", {"map": "Spaceport"})
        self.assertEqual(len(core.trial_rules(links, self.hairpin.id)), 2)
        # removing the rule that matches a slot unlinks just that slot
        links = core.unlink_trial_rule_matches(links, self.hairpin.id, self.early.key)
        self.assertEqual(
            core.trial_rules(links, self.hairpin.id),
            [{"map": "Spaceport", "condition": "Night Raid"}],
        )
        links = core.unlink_trial_rule_matches(links, self.hairpin.id, "garbage")
        self.assertIn(self.hairpin.id, links)
        links = core.remove_trial_rule(
            links, self.hairpin.id, {"map": "Spaceport", "condition": "Night Raid"}
        )
        self.assertEqual(links, {})


    def test_rule_only_trials_survive_event_cleanup(self):
        links = core.add_trial_rule({}, self.hairpin, {"condition": "Snowblind"})
        links = core.link_trial_event(links, self.hairpin, self.later.key)
        unlinked = core.unlink_trial_event(links, self.hairpin.id, self.later.key)
        self.assertEqual(core.trial_events(unlinked, self.hairpin.id), [])
        self.assertEqual(
            core.trial_rules(unlinked, self.hairpin.id),
            [{"map": "", "condition": "Snowblind"}],
        )
        # replacing an occurrence's trials keeps rule-only entries
        links2 = core.link_trial_event({}, self.hairpin, self.early.key)
        links2 = core.add_trial_rule(links2, self.bastion, {"condition": "Snowblind"})
        links2 = core.set_occurrence_trials(
            links2,
            self.early.key,
            {
                self.hairpin.id: {
                    "name": "Renamed",
                    "image_url": "",
                    "trial_id": "hair",
                }
            },
        )
        self.assertEqual(links2[self.hairpin.id]["trial_id"], "hair")
        self.assertEqual(
            core.trial_rules(links2, self.bastion.id),
            [{"map": "", "condition": "Snowblind"}],
        )
        # pruning events keeps rule-only entries and counts removed events only
        pruned, removed = core.prune_ended_trial_events(
            links, [self.later], self.later.end
        )
        self.assertEqual(removed, 1)
        self.assertEqual(core.trial_events(pruned, self.hairpin.id), [])
        self.assertEqual(
            core.trial_rules(pruned, self.hairpin.id),
            [{"map": "", "condition": "Snowblind"}],
        )

    def test_matching_occurrences_helper(self):
        occurrences = [self.early, self.later]
        rules = [{"map": "Pendola Pass"}, {"condition": "Bird City"}]
        self.assertEqual(
            core.matching_occurrences(occurrences, rules), [self.early, self.later]
        )
        self.assertEqual(
            core.matching_occurrences(occurrences, rules, NOW + timedelta(hours=1)),
            [self.later],
        )
        self.assertEqual(core.matching_occurrences(occurrences, []), [])
        self.assertEqual(core.matching_occurrences(occurrences, [{}]), [])

    def test_inherit_trial_rules_moves_rules_to_returning_trial(self):
        feed = core.normalize_trials(make_trials_payload())
        old_id = "weekly-trial:hair:337:111"
        links: dict = {
            old_id: {
                "trial_id": "hair",
                "name": "Old Hairpin",
                "image_url": "https://static.example/old.webp",
                "events": [],
                "rules": [{"map": "Spaceport", "condition": ""}],
            }
        }
        updated, carried = core.inherit_trial_rules(links, feed)
        self.assertEqual(carried, 1)
        self.assertNotIn(old_id, updated)
        self.assertEqual(
            core.trial_rules(updated, self.hairpin.id),
            [{"map": "Spaceport", "condition": ""}],
        )
        self.assertEqual(updated[self.hairpin.id]["trial_id"], "hair")
        self.assertEqual(updated[self.hairpin.id]["name"], self.hairpin.name)
        self.assertIn(old_id, links)  # input is not mutated
        self.assertEqual(core.inherit_trial_rules(updated, feed)[1], 0)

    def test_inherit_trial_rules_keeps_donor_events_and_current_rules(self):
        feed = core.normalize_trials(make_trials_payload())
        old_id = "weekly-trial:hair:337:111"
        links: dict = {
            old_id: {
                "trial_id": "hair",
                "name": "Old Hairpin",
                "image_url": "",
                "events": [self.later.key],
                "rules": [{"condition": "Snowblind"}],
            }
        }
        updated, carried = core.inherit_trial_rules(links, feed)
        self.assertEqual(carried, 1)
        self.assertEqual(updated[old_id]["events"], [self.later.key])
        self.assertEqual(updated[old_id]["rules"], [])
        self.assertEqual(
            core.trial_rules(updated, self.hairpin.id),
            [{"map": "", "condition": "Snowblind"}],
        )
        own = core.add_trial_rule(updated, self.hairpin, {"map": "Spaceport"})
        self.assertEqual(core.inherit_trial_rules(own, feed), (own, 0))
        # entries of the current week are never donors
        current = core.add_trial_rule({}, self.bastion, {"condition": "Snowblind"})
        current[self.bastion.id]["trial_id"] = "hair"
        result, moved = core.inherit_trial_rules(current, feed)
        self.assertEqual(moved, 0)
        self.assertEqual(core.trial_rules(result, self.hairpin.id), [])


class TrialProgressTests(unittest.TestCase):
    def test_no_milestones(self):
        progress = core.trial_progress(750, [])
        self.assertEqual(progress.points, 750)
        self.assertEqual(progress.milestones, ())
        self.assertEqual(progress.reached, ())
        self.assertIsNone(progress.next_milestone)
        self.assertIsNone(progress.remaining)
        self.assertIsNone(progress.target)
        self.assertEqual(progress.fraction, 0.0)
        self.assertFalse(progress.complete)

    def test_progress_between_milestones(self):
        progress = core.trial_progress(1500, [1000, 2000, 3000])
        self.assertEqual(progress.points, 1500)
        self.assertEqual(progress.milestones, (1000, 2000, 3000))
        self.assertEqual(progress.reached, (1000,))
        self.assertEqual(progress.next_milestone, 2000)
        self.assertEqual(progress.remaining, 500)
        self.assertEqual(progress.target, 3000)
        self.assertAlmostEqual(progress.fraction, 0.5)
        self.assertFalse(progress.complete)

    def test_zero_and_exact_hits(self):
        zero = core.trial_progress(0, [1000, 2000])
        self.assertEqual(zero.next_milestone, 1000)
        self.assertEqual(zero.remaining, 1000)
        self.assertEqual(zero.reached, ())
        exact = core.trial_progress(2000, [1000, 2000, 3000])
        self.assertEqual(exact.reached, (1000, 2000))
        self.assertEqual(exact.next_milestone, 3000)
        self.assertEqual(exact.remaining, 1000)

    def test_complete_and_overshoot(self):
        done = core.trial_progress(3000, [1000, 2000, 3000])
        self.assertTrue(done.complete)
        self.assertIsNone(done.next_milestone)
        self.assertIsNone(done.remaining)
        self.assertEqual(done.fraction, 1.0)
        over = core.trial_progress(4200, [1000, 2000, 3000])
        self.assertTrue(over.complete)
        self.assertEqual(over.points, 4200)
        self.assertEqual(over.fraction, 1.0)

    def test_messy_inputs(self):
        progress = core.trial_progress(1200, [2000, 0, -5, 1000, 1000, "3000", True, None])
        self.assertEqual(progress.milestones, (1000, 2000, 3000))
        self.assertEqual(progress.next_milestone, 2000)
        self.assertEqual(core.trial_progress(-50, [1000]).points, 0)
        self.assertEqual(core.trial_progress(5, []).points, 5)
        self.assertEqual(core.trial_progress("bad", [1000]).points, 0)


if __name__ == "__main__":
    unittest.main()




