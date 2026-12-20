"""Tests for the shared HTTPS trust setup (arc_conditions.tls)."""

from __future__ import annotations

import ssl
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from arc_conditions import api, tls, trial_images, updates

# Self-signed test CA; only used to prove an extra CA bundle is loaded.
TEST_CA_PEM = """-----BEGIN CERTIFICATE-----
MIIC/DCCAeSgAwIBAgIUNxYFGy3CCT2sB5AU8/meeRQ27J4wDQYJKoZIhvcNAQEL
BQAwHTEbMBkGA1UEAwwSYXJjcmFpZGVycy10ZXN0LWNhMCAXDTI2MTIyMDAwNDk1
N1oYDzIxMjYxMTI2MDA0OTU3WjAdMRswGQYDVQQDDBJhcmNyYWlkZXJzLXRlc3Qt
Y2EwggEiMA0GCSqGSIb3DQEBAQUAA4IBDwAwggEKAoIBAQDN+U5eZThheoFqMLaZ
/R5PCJxHqKE1KXkqckSJYYe6fzn9Y46NfDQSGtFxAvV6jGAM7FJn2iEJkCh2eu1Q
q3YYGerMJHxEVgk90q+mXqdEIuIh2/JfawF2wbCXWzIBUCVWutLWud8memUe/ypa
KnT9+i1krbwZOucAc3AK8z6ihMSvlJy4urnHaScOQCCP5DXD27mHjfgF8KiGQy7C
FTDtKU00rzY/1vnvwPqBPJbsYvUIC3kKCCHusNJNiCUccmTXQATovNZnn8WDY0ly
qphF6lTeM/OUQLmIg6Pu/hmN097OBfOiu6eDSXZNFufcC4qUNlksw8RpxSHq/g1r
2rmbAgMBAAGjMjAwMB0GA1UdDgQWBBSCvdqTb8xfAO4HmoPu76DJUalUQTAPBgNV
HRMBAf8EBTADAQH/MA0GCSqGSIb3DQEBCwUAA4IBAQDA9ioWbWqqmI0zTYnaySWQ
7JqyLLZh9GGD5Lv+TSnfvIvlK2SE9JuyNaMkL9/frtPSxtvBvOsnyHunSMZkMgZN
D98M6Yadq+5dTd0UYUsF3J+bX5jp60GQBi/cdEdr3uuEUXDvsbx+ChbLhLl8P1zY
qURMSWs1CsylFWdndSUrnGjHyxrAEAyJG4vHBzKAinx74TocuC1SA28ke2l11SXZ
aIwroxI9I8E6V4mAhei25F7OyMuENnQk8e/OgYODkP0wk5ztR/Wjc3NuRHG83/Ky
tvDRx2GiuaHTnnq87Jdiik61X0aGTs93G0ae9aFMWvadGgyBCMhj/W/4K8RDZgS6
-----END CERTIFICATE-----"""


class TlsContextTests(unittest.TestCase):
    def setUp(self):
        self._old_context = tls._context
        self._old_opener = tls._opener
        tls._context = None
        tls._opener = None
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        tls._context = self._old_context
        tls._opener = self._old_opener

    def test_context_is_cached_and_verifies(self):
        context = tls.ssl_context()
        self.assertIsInstance(context, ssl.SSLContext)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertIs(tls.ssl_context(), context)

    def test_certifi_bundle_is_added_to_the_context(self):
        baseline = ssl.create_default_context().cert_store_stats()["x509_ca"]
        with tempfile.TemporaryDirectory() as tmp:
            cafile = Path(tmp) / "ca.pem"
            cafile.write_text(TEST_CA_PEM, encoding="ascii")
            with mock.patch.object(
                tls, "_certifi_cafile", return_value=str(cafile)
            ):
                context = tls.ssl_context()
        self.assertGreater(context.cert_store_stats()["x509_ca"], baseline)

    def test_missing_or_broken_certifi_falls_back_to_system_store(self):
        with mock.patch.object(tls, "_certifi_cafile", return_value=None):
            context = tls.ssl_context()
        self.assertIsInstance(context, ssl.SSLContext)
        tls._context = None
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "broken.pem"
            broken.write_text("not a certificate", encoding="ascii")
            with mock.patch.object(
                tls, "_certifi_cafile", return_value=str(broken)
            ):
                context = tls.ssl_context()
        self.assertIsInstance(context, ssl.SSLContext)

    def test_build_opener_registers_https_handler_with_context(self):
        opener = tls._build_opener()
        handlers = [
            handler
            for handler in opener.handlers
            if isinstance(handler, urllib.request.HTTPSHandler)
        ]
        self.assertEqual(len(handlers), 1)
        self.assertIs(handlers[0]._context, tls.ssl_context())

    def test_urlopen_goes_through_the_shared_opener(self):
        request = urllib.request.Request("https://example.test/x")
        sentinel = object()
        opener = mock.Mock()
        opener.open.return_value = sentinel
        with mock.patch.object(tls, "_build_opener", return_value=opener) as builder:
            self.assertIs(tls.urlopen(request, timeout=7.5), sentinel)
            self.assertIs(tls.urlopen(request, timeout=1.0), sentinel)
        self.assertEqual(builder.call_count, 1)
        opener.open.assert_any_call(request, timeout=7.5)
        opener.open.assert_any_call(request, timeout=1.0)
        self.assertEqual(opener.open.call_count, 2)


class NetworkHelpersUseTlsTests(unittest.TestCase):
    def test_http_helpers_use_tls_urlopen(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"conditions": []}'

        called = []

        def fake_urlopen(request, timeout):
            called.append((request, timeout))
            return FakeResponse()

        with mock.patch.object(tls, "urlopen", side_effect=fake_urlopen):
            self.assertEqual(
                api._http_get("https://example.test/a", 5.0), b'{"conditions": []}'
            )
            self.assertEqual(
                trial_images._http_get("https://example.test/b", 6.0),
                b'{"conditions": []}',
            )
            parsed = updates._http_get_json("https://example.test/c", 7.0)
        self.assertEqual(parsed, {"conditions": []})
        self.assertEqual([item[1] for item in called], [5.0, 6.0, 7.0])


if __name__ == "__main__":
    unittest.main()
