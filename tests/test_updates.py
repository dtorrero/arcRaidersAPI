"""Tests for the GitHub Releases update check (arc_conditions.updates)."""

from __future__ import annotations

import unittest

from arc_conditions import updates


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(updates.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(updates.parse_version("1.10.0"), (1, 10, 0))
        self.assertEqual(updates.parse_version("2.0"), (2, 0))
        self.assertEqual(updates.parse_version("nonsense"), ())

    def test_is_newer(self):
        self.assertFalse(updates.is_newer("v1.2.3", "1.2.3"))
        self.assertFalse(updates.is_newer("1.2.0-beta", "1.2.0"))
        self.assertTrue(updates.is_newer("v1.2.4", "1.2.3"))
        self.assertTrue(updates.is_newer("v2.0.0", "1.9.9"))
        self.assertTrue(updates.is_newer("1.10.0", "1.9.9"))
        self.assertFalse(updates.is_newer("1.2.0", "1.2.0.1"))
        self.assertFalse(updates.is_newer("", "1.0.0"))
        self.assertFalse(updates.is_newer("v1.0.0", "junk"))

    def test_check_enabled_only_on_windows(self):
        self.assertTrue(updates.check_enabled("win32"))
        self.assertTrue(updates.check_enabled("win64"))
        self.assertFalse(updates.check_enabled("linux"))
        self.assertFalse(updates.check_enabled("darwin"))


class FetchLatestReleaseTests(unittest.TestCase):
    def test_parses_release_and_prefers_setup_asset(self):
        payload = {
            "tag_name": "v1.3.0",
            "html_url": "https://github.com/dtorrero/arcRaidersAPI/releases/tag/v1.3.0",
            "assets": [
                {"name": "notes.txt", "browser_download_url": "https://x/notes.txt"},
                {"name": "portable.exe", "browser_download_url": "https://x/portable.exe"},
                {
                    "name": "ArcRaidersConditions-Setup-1.3.0.exe",
                    "browser_download_url": "https://x/setup.exe",
                },
            ],
        }
        calls = []

        def opener(url, timeout):
            calls.append((url, timeout))
            return payload

        info = updates.fetch_latest_release(opener=opener)
        self.assertIsNotNone(info)
        self.assertEqual(info.version, "1.3.0")
        self.assertEqual(info.tag, "v1.3.0")
        self.assertEqual(info.download_url, "https://x/setup.exe")
        self.assertEqual(info.page_url, payload["html_url"])
        self.assertEqual(calls[0][0], updates.RELEASES_API_URL)

    def test_falls_back_to_any_exe_or_none(self):
        payload = {
            "tag_name": "v1.3.0",
            "assets": [
                {"name": "portable.exe", "browser_download_url": "https://x/portable.exe"}
            ],
        }
        info = updates.fetch_latest_release(opener=lambda url, timeout: payload)
        self.assertEqual(info.download_url, "https://x/portable.exe")
        self.assertEqual(info.page_url, updates.RELEASES_PAGE_URL)
        empty = updates.fetch_latest_release(
            opener=lambda url, timeout: {"tag_name": "v1.3.0"}
        )
        self.assertIsNone(empty.download_url)

    def test_failures_yield_none(self):
        def broken(url, timeout):
            raise OSError("offline")

        self.assertIsNone(updates.fetch_latest_release(opener=broken))
        self.assertIsNone(updates.fetch_latest_release(opener=lambda url, timeout: None))
        self.assertIsNone(
            updates.fetch_latest_release(opener=lambda url, timeout: {"assets": []})
        )


if __name__ == "__main__":
    unittest.main()
