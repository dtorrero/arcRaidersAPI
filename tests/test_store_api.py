"""Tests for arc_conditions.store and arc_conditions.api."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from arc_conditions import api, core, resource_path, store, trial_images


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_config_dir_per_platform(self):
        linux = store.config_dir(
            env={"XDG_CONFIG_HOME": "/tmp/xdg"}, platform="linux", home="/home/u"
        )
        self.assertEqual(linux, Path("/tmp/xdg/arcraiders-map-conditions"))
        linux_default = store.config_dir(env={}, platform="linux", home="/home/u")
        self.assertEqual(linux_default, Path("/home/u/.config/arcraiders-map-conditions"))
        mac = store.config_dir(env={}, platform="darwin", home="/Users/u")
        self.assertEqual(
            mac, Path("/Users/u/Library/Application Support/arcraiders-map-conditions")
        )
        self.assertTrue(str(store.config_dir(env={}, platform="win32", home="/home/u")).endswith("arcraiders-map-conditions"))

    def test_state_path_uses_app_dir(self):
        path = store.state_path(env={"XDG_CONFIG_HOME": "/tmp/xdg"}, platform="linux", home="/home/u")
        self.assertEqual(path, Path("/tmp/xdg/arcraiders-map-conditions/state.json"))

    def test_default_state_and_sanitize(self):
        state = store.default_state()
        self.assertIsNone(state["region"])
        self.assertEqual(state["favorites"], [])
        self.assertEqual(state["favorite_regions"], {})
        self.assertEqual(state["notes"], {})
        self.assertEqual(state["trial_links"], {})
        self.assertEqual(state["trial_points"], {})
        self.assertEqual(store.STATE_VERSION, 5)
        self.assertEqual(state["filters"], core.Filters().to_dict())

        key_a = "Buried City::Bird City::2026-12-16T04:00:00Z"
        key_b = "Pendola Pass::Snowblind::2026-12-16T05:00:00Z"
        cleaned = store.sanitize_state(
            {
                "region": "mars",
                "favorites": [key_a, "", 5, key_a, key_b, "Legacy::Pair"],
                "notes": {
                    key_a: " note ",
                    key_b: "   ",
                    "Legacy::Pair": "old pair note",
                    7: "x",
                },
                "filters": {"kind": "major", "window": "all"},
            }
        )
        self.assertIsNone(cleaned["region"])
        self.assertEqual(cleaned["favorites"], [key_a, key_b])
        self.assertEqual(cleaned["notes"], {key_a: " note "})
        self.assertEqual(cleaned["filters"]["kind"], "major")
        self.assertEqual(cleaned["filters"]["window"], "all")
        self.assertEqual(store.sanitize_state("garbage"), store.default_state())

    def test_sanitize_favorite_regions(self):
        key_a = "Buried City::Bird City::2026-12-16T04:00:00Z"
        key_b = "Pendola Pass::Snowblind::2026-12-16T05:00:00Z"
        key_c = "Pendola Pass::Ceasefire::2026-12-16T06:00:00Z"
        orphan = "Pendola Pass::Night Raid::2026-12-16T07:00:00Z"
        cleaned = store.sanitize_state(
            {
                "favorites": [key_a, key_b, key_c],
                "favorite_regions": {
                    key_a: "europe",
                    key_b: "mars",
                    key_c: 5,
                    orphan: "europe",
                    "Legacy::Pair": "europe",
                    7: "europe",
                },
            }
        )
        self.assertEqual(cleaned["favorite_regions"], {key_a: "europe"})
        # entries are only kept for keys that survived in "favorites"
        self.assertEqual(
            store.sanitize_state({"favorite_regions": {key_a: "europe"}})[
                "favorite_regions"
            ],
            {},
        )
        self.assertEqual(
            store.sanitize_state(
                {"favorites": [key_a], "favorite_regions": ["europe"]}
            )["favorite_regions"],
            {},
        )


    def test_sanitize_trial_links(self):
        key_a = "Buried City::Bird City::2026-12-16T04:00:00Z"
        key_b = "Pendola Pass::Snowblind::2026-12-16T05:00:00Z"
        trial_id = "weekly-trial:hair:337:388774158"
        cleaned = store.sanitize_state(
            {
                "trial_links": {
                    trial_id: {
                        "name": "Hairpin",
                        "image_url": "https://static.example/h.webp",
                        "events": [key_b, key_a, key_a, "Legacy::Pair", 5],
                    },
                    "no-events": {"name": "No events", "image_url": "", "events": ["bad"]},
                    "bad-entry": "nope",
                    7: {"events": [key_a]},
                }
            }
        )
        self.assertEqual(list(cleaned["trial_links"]), [trial_id])
        entry = cleaned["trial_links"][trial_id]
        self.assertEqual(entry["name"], "Hairpin")
        self.assertEqual(entry["image_url"], "https://static.example/h.webp")
        self.assertEqual(entry["events"], sorted([key_a, key_b]))
        self.assertEqual(store.sanitize_state({})["trial_links"], {})
        self.assertEqual(store.sanitize_state({"trial_links": "junk"})["trial_links"], {})

    def test_sanitize_trial_rules(self):
        key_a = "Buried City::Bird City::2026-12-16T04:00:00Z"
        trial_id = "weekly-trial:hair:337:388774158"
        cleaned = store.sanitize_state(
            {
                "trial_links": {
                    trial_id: {
                        "trial_id": "hair",
                        "name": "Hairpin",
                        "image_url": "https://static.example/h.webp",
                        "events": [key_a],
                        "rules": [
                            {"map": "Spaceport", "condition": ""},
                            {"map": " Spaceport "},
                            {"map": "", "condition": "Snowblind"},
                            {"condition": "Snowblind"},
                            {"map": " ", "condition": ""},
                            {"map": "Spaceport", "condition": "Snowblind"},
                            "junk",
                        ],
                    },
                    "rules-only": {
                        "trial_id": "bastion",
                        "name": "Bastion",
                        "image_url": "https://static.example/b.webp",
                        "rules": [{"condition": "Ceasefire"}],
                    },
                    "empty-rules": {"name": "Empty", "events": [], "rules": [{}]},
                    "junk-rules": {"name": "Junk", "rules": "nope"},
                }
            }
        )
        self.assertEqual(list(cleaned["trial_links"]), [trial_id, "rules-only"])
        entry = cleaned["trial_links"][trial_id]
        self.assertEqual(entry["trial_id"], "hair")
        self.assertEqual(entry["events"], [key_a])
        self.assertEqual(
            entry["rules"],
            [
                {"map": "", "condition": "Snowblind"},
                {"map": "Spaceport", "condition": ""},
                {"map": "Spaceport", "condition": "Snowblind"},
            ],
        )
        rules_only = cleaned["trial_links"]["rules-only"]
        self.assertEqual(rules_only["trial_id"], "bastion")
        self.assertEqual(rules_only["events"], [])
        self.assertEqual(rules_only["rules"], [{"map": "", "condition": "Ceasefire"}])

    def test_sanitize_trial_points(self):
        cleaned = store.sanitize_state(
            {
                "trial_points": {
                    "weekly-trial:a:1:2": 1500,
                    "weekly-trial:b:1:2": 2000.0,
                    "weekly-trial:c:1:2": 0,
                    "weekly-trial:d:1:2": -10,
                    "weekly-trial:e:1:2": "1500",
                    "weekly-trial:f:1:2": True,
                    "weekly-trial:g:1:2": 12.5,
                    "": 5,
                    7: 5,
                }
            }
        )
        self.assertEqual(
            cleaned["trial_points"],
            {"weekly-trial:a:1:2": 1500, "weekly-trial:b:1:2": 2000},
        )
        self.assertEqual(store.sanitize_state({"trial_points": "junk"})["trial_points"], {})

    def test_cache_dir_per_platform(self):
        self.assertEqual(
            store.cache_dir(env={"XDG_CACHE_HOME": "/tmp/cache"}, platform="linux", home="/home/u"),
            Path("/tmp/cache/arcraiders-map-conditions"),
        )
        self.assertEqual(
            store.cache_dir(env={}, platform="linux", home="/home/u"),
            Path("/home/u/.cache/arcraiders-map-conditions"),
        )
        self.assertEqual(
            store.cache_dir(env={}, platform="darwin", home="/Users/u"),
            Path("/Users/u/Library/Caches/arcraiders-map-conditions"),
        )
        self.assertTrue(
            str(store.cache_dir(env={}, platform="win32", home="/home/u")).endswith(
                "arcraiders-map-conditions"
            )
        )

    def test_load_missing_and_corrupt_files(self):
        missing = self.tmp / "missing.json"
        self.assertEqual(store.load_state(missing), store.default_state())
        corrupt = self.tmp / "corrupt.json"
        corrupt.write_text("{ not json", encoding="utf-8")
        self.assertEqual(store.load_state(corrupt), store.default_state())

    def test_save_load_roundtrip_and_no_leftover_temp_files(self):
        path = self.tmp / "nested" / "state.json"
        state = store.default_state()
        state["region"] = "europe"
        key = "Pendola Pass::Snowblind::2026-12-16T05:00:00Z"
        state["favorites"] = [key]
        state["favorite_regions"] = {key: "europe"}
        state["notes"] = {key: "bring a rifle"}
        state["trial_links"] = {
            "weekly-trial:hair:337:388774158": {
                "trial_id": "hair",
                "name": "Damage ARC using Hairpin",
                "image_url": "https://static.example/hairpin.webp",
                "events": [key],
                "rules": [{"map": "Spaceport", "condition": ""}],
            }
        }
        state["trial_points"] = {"weekly-trial:hair:337:388774158": 1750}
        state["filters"] = core.Filters(kind="major", window="24h").to_dict()
        written = store.save_state(state, path)
        self.assertEqual(written, path)
        self.assertTrue(path.exists())
        self.assertEqual([item.name for item in path.parent.iterdir()], ["state.json"])
        self.assertEqual(store.load_state(path), state)
        self.assertTrue(path.read_text(encoding="utf-8").endswith("\n"))

    def test_export_and_import(self):
        path = self.tmp / "export.json"
        key = "Pendola Pass::Snowblind::2026-12-16T05:00:00Z"
        state = {
            "region": "brazil",
            "favorites": [key],
            "favorite_regions": {key: "brazil"},
            "notes": {key: "n"},
            "trial_points": {"weekly-trial:x:1:2": 1500},
            "filters": {"window": "live"},
        }
        store.export_state(state, path)
        loaded = store.import_state(path)
        self.assertEqual(loaded["region"], "brazil")
        self.assertEqual(loaded["favorites"], [key])
        self.assertEqual(loaded["favorite_regions"], {key: "brazil"})
        self.assertEqual(loaded["notes"], {key: "n"})
        self.assertEqual(loaded["trial_points"], {"weekly-trial:x:1:2": 1500})
        self.assertEqual(loaded["filters"]["window"], "live")
        with self.assertRaises(store.StateError):
            store.import_state(self.tmp / "missing.json")
        bad = self.tmp / "bad.json"
        bad.write_text("[1, 2, 3]", encoding="utf-8")
        with self.assertRaises(store.StateError):
            store.import_state(bad)


class ApiTests(unittest.TestCase):
    PAYLOAD = {
        "conditions": [
            {
                "type": "minor",
                "conditionName": "Bird City",
                "mapDisplayName": "Buried City",
                "regions": {},
            }
        ]
    }

    def setUp(self):
        api.clear_cache()
        self.addCleanup(api.clear_cache)
        self.calls: list[tuple[str, float]] = []

    def fake_opener(self, body: bytes | str | None = None, error: Exception | None = None):
        def opener(url: str, timeout: float) -> bytes:
            self.calls.append((url, timeout))
            if error is not None:
                raise error
            if body is not None:
                return body
            return json.dumps(self.PAYLOAD).encode("utf-8")

        return opener

    def test_fetch_parses_response_and_caches(self):
        opener = self.fake_opener()
        first = api.fetch_conditions(opener=opener)
        self.assertEqual(first, self.PAYLOAD)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], api.API_URL)
        self.assertEqual(self.calls[0][1], api.DEFAULT_TIMEOUT)

        second = api.fetch_conditions(opener=opener)
        self.assertIs(second, first)
        self.assertEqual(len(self.calls), 1)

    def test_force_and_zero_ttl_bypass_cache(self):
        opener = self.fake_opener()
        api.fetch_conditions(opener=opener)
        api.fetch_conditions(opener=opener, force=True)
        self.assertEqual(len(self.calls), 2)
        api.fetch_conditions(opener=opener, ttl=0)
        self.assertEqual(len(self.calls), 3)

    def test_clear_cache_forces_refetch(self):
        opener = self.fake_opener()
        api.fetch_conditions(opener=opener)
        api.clear_cache()
        api.fetch_conditions(opener=opener)
        self.assertEqual(len(self.calls), 2)

    def test_text_bodies_are_accepted(self):
        opener = self.fake_opener(body=json.dumps(self.PAYLOAD))
        self.assertEqual(api.fetch_conditions(opener=opener), self.PAYLOAD)

    def test_invalid_json_and_wrong_shape_raise_api_error(self):
        with self.assertRaises(api.ApiError):
            api.fetch_conditions(opener=self.fake_opener(body=b"not json"))
        with self.assertRaises(api.ApiError):
            api.fetch_conditions(opener=self.fake_opener(body=b'{"conditions": {}}'))
        with self.assertRaises(api.ApiError):
            api.fetch_conditions(opener=self.fake_opener(body=b"[]"))
        with self.assertRaises(api.ApiError):
            api.fetch_conditions(opener=self.fake_opener(body=b"\xff\xfe"))

    def test_network_failures_are_wrapped(self):
        error = OSError("connection refused")
        with self.assertRaises(api.ApiError) as ctx:
            api.fetch_conditions(opener=self.fake_opener(error=error))
        self.assertIn("Network error", str(ctx.exception))

        with self.assertRaises(api.ApiError) as ctx:
            api.fetch_conditions(opener=self.fake_opener(error=TimeoutError()))
        self.assertIn("timed out", str(ctx.exception))

        custom = api.ApiError("boom")
        with self.assertRaises(api.ApiError) as ctx:
            api.fetch_conditions(opener=self.fake_opener(error=custom))
        self.assertIs(ctx.exception, custom)

    def _trials_opener(self, payload: dict | None = None, body: bytes | str | None = None, error: Exception | None = None):
        def opener(url: str, timeout: float) -> bytes:
            self.calls.append((url, timeout))
            if error is not None:
                raise error
            if body is not None:
                return body
            return json.dumps(payload or {"data": []}).encode("utf-8")

        return opener

    def test_fetch_trials_parses_and_caches(self):
        payload = {"data": [{"id": "weekly-trial:x", "name": "X"}], "weeks": []}
        opener = self._trials_opener(payload=payload)
        first = api.fetch_trials(opener=opener)
        self.assertEqual(first, payload)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], api.TRIALS_URL)
        second = api.fetch_trials(opener=opener)
        self.assertIs(second, first)
        self.assertEqual(len(self.calls), 1)
        api.fetch_trials(opener=opener, force=True)
        self.assertEqual(len(self.calls), 2)
        api.fetch_trials(opener=opener, ttl=0)
        self.assertEqual(len(self.calls), 3)

    def test_fetch_trials_errors_and_cache_clearing(self):
        with self.assertRaises(api.ApiError):
            api.fetch_trials(opener=self._trials_opener(body=b"not json"))
        with self.assertRaises(api.ApiError):
            api.fetch_trials(opener=self._trials_opener(body=b'{"data": {}}'))
        with self.assertRaises(api.ApiError):
            api.fetch_trials(opener=self._trials_opener(body=b'{"weeks": []}'))
        with self.assertRaises(api.ApiError):
            api.fetch_trials(opener=self._trials_opener(error=OSError("down")))
        payload = {"data": []}
        opener = self._trials_opener(payload=payload)
        before = len(self.calls)
        api.fetch_trials(opener=opener)
        api.fetch_conditions(opener=self.fake_opener())
        self.assertEqual(len(self.calls), before + 2)
        api.clear_cache()
        api.fetch_trials(opener=opener)
        api.fetch_conditions(opener=self.fake_opener())
        self.assertEqual(len(self.calls), before + 4)

    def test_failed_fetch_does_not_populate_cache(self):
        with self.assertRaises(api.ApiError):
            api.fetch_conditions(opener=self.fake_opener(body=b"oops"))
        payload = api.fetch_conditions(opener=self.fake_opener())
        self.assertEqual(payload, self.PAYLOAD)


class TrialImageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name)

    def test_cache_file_is_deterministic(self):
        first = trial_images.cache_file("https://static.example/a.webp", self.directory)
        second = trial_images.cache_file("https://static.example/a.webp", self.directory)
        other = trial_images.cache_file("https://static.example/b.webp", self.directory)
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)
        self.assertEqual(first.parent, self.directory)
        self.assertTrue(first.name.endswith(".webp"))

    def test_download_missing_caches_and_skips_existing(self):
        calls: list[str] = []

        def opener(url: str, timeout: float) -> bytes:
            calls.append(url)
            if url.endswith("broken.webp"):
                raise OSError("boom")
            return b"RIFF-fake-webp"

        downloaded = trial_images.download_missing(
            [
                "https://static.example/ok.webp",
                "https://static.example/ok.webp",
                "https://static.example/broken.webp",
                "",
                "not-a-url",
            ],
            directory=self.directory,
            opener=opener,
        )
        self.assertEqual(downloaded, ["https://static.example/ok.webp"])
        self.assertEqual(calls.count("https://static.example/ok.webp"), 1)
        self.assertTrue(
            trial_images.cache_file("https://static.example/ok.webp", self.directory).exists()
        )
        calls.clear()
        downloaded = trial_images.download_missing(
            ["https://static.example/ok.webp"], directory=self.directory, opener=opener
        )
        self.assertEqual(downloaded, [])
        self.assertEqual(calls, [])

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_find_score_box_detects_glyph_and_ignores_noise(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (439, 670), (40, 42, 48))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 438, 200), fill=(246, 239, 228))
        draw.rounded_rectangle(
            (212, 518, 227, 544), radius=7, outline=(250, 242, 228), width=3
        )
        for star_x in (150, 200, 250):
            draw.rectangle((star_x, 575, star_x + 34, 605), fill=(147, 140, 131))
        box = trial_images.find_score_box(image)
        self.assertIsNotNone(box)
        x0, y0, x1, y1 = box
        self.assertLessEqual(abs(x0 - 212), 2)
        self.assertLessEqual(abs(y0 - 518), 2)
        self.assertLessEqual(abs(x1 - 227), 2)
        self.assertLessEqual(abs(y1 - 544), 2)
        plain = Image.new("RGB", (439, 670), (40, 42, 48))
        self.assertIsNone(trial_images.find_score_box(plain))

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_compose_score_draws_digits_without_capsule(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (439, 670), (40, 42, 48, 255))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle(
            (212, 518, 227, 544), radius=7, outline=(250, 242, 228), width=3
        )
        original = image.tobytes()
        self.assertEqual(trial_images.compose_score(image, 0).tobytes(), original)
        scored = trial_images.compose_score(image, 1750)
        self.assertEqual(scored.mode, "RGBA")
        self.assertNotEqual(scored.tobytes(), original)
        pixels = scored.convert("RGB").load()
        # The erased glyph’s top-centre pixel (between the drawn digits) is
        # photo background again — no cream capsule, no leftover ring.
        self.assertLess(max(pixels[220, 520]), 100)
        # Digits are drawn as cream strokes centred on the old glyph.
        cream = [
            (x, y)
            for x in range(180, 262)
            for y in range(514, 549)
            if pixels[x, y][0] > 235 and pixels[x, y][1] > 225 and pixels[x, y][2] > 205
        ]
        self.assertGreater(len(cream), 300)
        xs = [point[0] for point in cream]
        self.assertLessEqual(abs((min(xs) + max(xs)) // 2 - 220), 2)
        # Most of the digit area stays photo background — a capsule would
        # have filled the whole rectangle with cream.
        dark_inside = sum(
            1
            for x in range(180, 262)
            for y in range(514, 549)
            if max(pixels[x, y]) < 90
        )
        self.assertGreater(dark_inside, 800)
        plain = Image.new("RGBA", (200, 300), (40, 42, 48, 255))
        before = plain.tobytes()
        self.assertEqual(trial_images.compose_score(plain, 1750).tobytes(), before)

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_compose_score_preserves_transparency_and_ignores_hidden_rgb(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (439, 670), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 300, 400, 620), fill=(40, 42, 48, 255))
        draw.rounded_rectangle(
            (212, 518, 227, 544), radius=7, outline=(250, 242, 228, 255), width=3
        )
        # Junk RGB hidden under fully transparent pixels, like the WebP cards.
        pixels = image.load()
        for y in range(0, 120):
            for x in range(0, 439):
                pixels[x, y] = (0, 0, 255, 0)
        alpha = image.getchannel("A")
        scored = trial_images.compose_score(image, 1750)
        self.assertEqual(scored.mode, "RGBA")
        self.assertEqual(scored.getchannel("A").tobytes(), alpha.tobytes())
        result = scored.load()
        self.assertEqual(result[10, 10], (0, 0, 0, 0))
        rgb = scored.convert("RGB").load()
        cream = [
            (x, y)
            for x in range(180, 262)
            for y in range(514, 549)
            if rgb[x, y][0] > 235 and rgb[x, y][1] > 225 and rgb[x, y][2] > 205
        ]
        self.assertGreater(len(cream), 300)

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_compose_score_fills_earned_stars_yellow(self):
        from PIL import Image, ImageDraw

        def card() -> Image.Image:
            image = Image.new("RGBA", (439, 670), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.rectangle((20, 42, 419, 627), fill=(40, 42, 48, 255))
            draw.rounded_rectangle(
                (212, 518, 227, 544), radius=7, outline=(250, 242, 228, 255), width=3
            )
            return image

        def gold_stars(image: Image.Image) -> list[bool]:
            pixels = image.convert("RGB").load()
            hits: list[bool] = []
            for cx, cy, radius in trial_images.star_geometry((20, 42, 420, 628)):
                found = False
                for x in range(int(cx - radius), int(cx + radius) + 1):
                    for y in range(int(cy - radius), int(cy + radius) + 1):
                        red, green, blue = pixels[x, y]
                        if red > 200 and 120 < green < 200 and blue < 110:
                            found = True
                            break
                    if found:
                        break
                hits.append(found)
            return hits

        geometry = trial_images.star_geometry((20, 42, 420, 628))
        self.assertEqual(len(geometry), 3)
        self.assertTrue(geometry[0][0] < geometry[1][0] < geometry[2][0])
        base = card()
        composed = trial_images.compose_score(base, 1500, stars=0)
        self.assertEqual(gold_stars(composed), [False, False, False])
        self.assertEqual(
            gold_stars(trial_images.compose_score(base, 1500, stars=1)),
            [True, False, False],
        )
        self.assertEqual(
            gold_stars(trial_images.compose_score(base, 1500, stars=2)),
            [True, True, False],
        )
        self.assertEqual(
            gold_stars(trial_images.compose_score(base, 1500, stars=3)),
            [True, True, True],
        )
        self.assertEqual(
            gold_stars(trial_images.compose_score(base, 1500, stars=9)),
            [True, True, True],
        )
        self.assertEqual(
            gold_stars(trial_images.compose_score(base, 0, stars=1)),
            [True, False, False],
        )
        self.assertEqual(
            trial_images.compose_score(base, 0, stars=0).tobytes(), base.tobytes()
        )

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_fit_artwork_rgba_trims_margins_and_normalises_templates(self):
        from PIL import Image

        def card(content_box: tuple[int, int, int, int]) -> Image.Image:
            canvas = Image.new("RGBA", (439, 670), (0, 0, 0, 0))
            x0, y0, x1, y1 = content_box
            block = Image.new(
                "RGBA", (x1 - x0 + 1, y1 - y0 + 1), (240, 235, 220, 255)
            )
            canvas.paste(block, (x0, y0))
            return canvas

        standard = card((20, 42, 419, 627))  # 400 × 586, like most cards
        tall = card((21, 10, 420, 660))  # 400 × 651, map-specific header tab
        size = (146, 214)
        fitted_standard = trial_images.fit_artwork_rgba(standard, size)
        fitted_tall = trial_images.fit_artwork_rgba(tall, size)
        for fitted in (fitted_standard, fitted_tall):
            self.assertEqual(fitted.size, size)
            self.assertEqual(fitted.mode, "RGBA")
        standard_bounds = fitted_standard.getchannel("A").getbbox()
        self.assertEqual(standard_bounds, (0, 0, 146, 214))
        tall_bounds = fitted_tall.getchannel("A").getbbox()
        self.assertEqual(tall_bounds[1], 0)
        self.assertEqual(tall_bounds[3], 214)
        self.assertLess(tall_bounds[2] - tall_bounds[0], 146)
        self.assertLessEqual(abs(tall_bounds[0] - (146 - tall_bounds[2])), 1)
        blank = trial_images.fit_artwork_rgba(
            Image.new("RGBA", (10, 10), (0, 0, 0, 0)), size
        )
        self.assertEqual(blank.size, size)
        self.assertIsNone(blank.getchannel("A").getbbox())

    @unittest.skipUnless(trial_images.pillow_available(), "Pillow not installed")
    def test_render_score_digits_draws_every_digit_in_style(self):
        fill = (250, 242, 228)
        for char in "0123456789":
            layer = trial_images.render_score_digits(char, 27, fill)
            self.assertEqual(layer.size, (16, 27), char)
            alpha = layer.getchannel("A")
            bounds = alpha.getbbox()
            self.assertIsNotNone(bounds, char)
            # Every digit fills the full glyph height like the printed “0”.
            self.assertEqual(bounds[1], 0, char)
            self.assertEqual(bounds[3], 27, char)
            opaque = sum(alpha.histogram()[129:])
            self.assertGreater(opaque, 60, char)
        text = trial_images.render_score_digits("1750", 27, fill)
        self.assertEqual(text.size, (3 * 19 + 16, 27))
        # The slashed zero has an open counter: its centre column keeps holes.
        zero = trial_images.render_score_digits("0", 27, fill).getchannel("A")
        self.assertLess(sum(1 for x in range(16) if zero.getpixel((x, 13)) > 128), 16)
        scaled = trial_images.render_score_digits("12", 54, fill)
        self.assertEqual(scaled.size, ((19 + 16) * 2, 54))

    def test_photo_cache_returns_none_for_missing_files(self):
        cache = trial_images.PhotoCache(self.directory)
        self.assertIsNone(cache.get("", (20, 20)))
        self.assertIsNone(cache.get("https://static.example/missing.webp", (20, 20)))
        self.assertIsInstance(trial_images.pillow_available(), bool)


class SkippedUpdateTests(unittest.TestCase):
    def test_default_and_sanitize(self):
        self.assertIsNone(store.default_state()["skipped_update"])
        self.assertIsNone(store.sanitize_state({})["skipped_update"])
        self.assertEqual(
            store.sanitize_state({"skipped_update": " 1.2.3 "})["skipped_update"],
            "1.2.3",
        )
        self.assertIsNone(store.sanitize_state({"skipped_update": 42})["skipped_update"])
        self.assertIsNone(store.sanitize_state({"skipped_update": "   "})["skipped_update"])


class ResourcePathTests(unittest.TestCase):
    def test_source_path_points_at_package_assets(self):
        icon = resource_path("assets", "icon.png")
        self.assertTrue(icon.exists())
        self.assertEqual(icon.parts[-2:], ("assets", "icon.png"))

    def test_frozen_path_uses_meipass(self):
        import sys

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bundled = base / "arc_conditions" / "assets"
            bundled.mkdir(parents=True)
            (bundled / "icon.png").write_bytes(b"png")
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(
                sys, "_MEIPASS", str(base), create=True
            ):
                self.assertEqual(resource_path("assets", "icon.png"), bundled / "icon.png")
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(
                sys, "_MEIPASS", str(base / "missing"), create=True
            ), mock.patch.object(sys, "executable", str(base / "app.exe")):
                self.assertEqual(
                    resource_path("assets", "icon.png"),
                    base / "missing" / "arc_conditions" / "assets" / "icon.png",
                )


if __name__ == "__main__":
    unittest.main()

