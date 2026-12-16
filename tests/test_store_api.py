"""Tests for arc_conditions.store and arc_conditions.api."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from arc_conditions import api, core, store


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
        self.assertEqual(state["notes"], {})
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
        state["notes"] = {key: "bring a rifle"}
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
            "notes": {key: "n"},
            "filters": {"window": "live"},
        }
        store.export_state(state, path)
        loaded = store.import_state(path)
        self.assertEqual(loaded["region"], "brazil")
        self.assertEqual(loaded["favorites"], [key])
        self.assertEqual(loaded["notes"], {key: "n"})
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

    def test_failed_fetch_does_not_populate_cache(self):
        with self.assertRaises(api.ApiError):
            api.fetch_conditions(opener=self.fake_opener(body=b"oops"))
        payload = api.fetch_conditions(opener=self.fake_opener())
        self.assertEqual(payload, self.PAYLOAD)


if __name__ == "__main__":
    unittest.main()

