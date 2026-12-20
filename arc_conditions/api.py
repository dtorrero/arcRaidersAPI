"""HTTP access to the Arc Raiders map-conditions endpoint."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from . import tls

API_URL = "https://arcraiders.com/external-api/map-conditions"
CACHE_TTL = 60.0
TRIALS_URL = "https://metaforge.app/api/arc-raiders/weekly-trials"
TRIALS_CACHE_TTL = 3600.0
DEFAULT_TIMEOUT = 15.0
USER_AGENT = "arcraiders-conditions-viewer/1.0"

# An opener takes (url, timeout) and returns the raw response body as bytes.
Opener = Callable[[str, float], bytes]


class ApiError(RuntimeError):
    """Raised when the endpoint cannot be reached or returns invalid data."""


_lock = threading.Lock()
_cache: tuple[float, dict[str, Any]] | None = None
_trials_lock = threading.Lock()
_trials_cache: tuple[float, dict[str, Any]] | None = None


def clear_cache() -> None:
    """Drop the in-memory response caches (map conditions and trials)."""
    global _cache, _trials_cache
    with _lock:
        _cache = None
    with _trials_lock:
        _trials_cache = None


def _http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with tls.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(f"API returned HTTP {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"Network error: {exc.reason}") from exc
    except TimeoutError as exc:
        raise ApiError("Request timed out") from exc
    except OSError as exc:
        raise ApiError(f"Network error: {exc}") from exc


def _parse_payload(raw: bytes | str) -> dict[str, Any]:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ApiError("API response was not valid UTF-8") from exc
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise ApiError(f"API returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("conditions"), list):
        raise ApiError("Unexpected API response shape (missing 'conditions' list)")
    return payload


def fetch_conditions(
    *,
    force: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Opener | None = None,
    ttl: float | None = None,
) -> dict[str, Any]:
    """Return the parsed map-conditions payload, cached for ``ttl`` seconds.

    The upstream endpoint serves ``cache-control: max-age=60`` so the default
    TTL matches that.  Pass ``force=True`` (or ``ttl=0``) to bypass the cache.
    """
    global _cache
    effective_ttl = CACHE_TTL if ttl is None else ttl
    with _lock:
        cached = _cache
    if not force and cached is not None and (time.monotonic() - cached[0]) < effective_ttl:
        return cached[1]

    fetch = opener or _http_get
    try:
        raw = fetch(API_URL, timeout)
    except ApiError:
        raise
    except TimeoutError as exc:
        raise ApiError("Request timed out") from exc
    except OSError as exc:
        raise ApiError(f"Network error: {exc}") from exc

    payload = _parse_payload(raw)
    with _lock:
        _cache = (time.monotonic(), payload)
    return payload


def _parse_trials_payload(raw: bytes | str) -> dict[str, Any]:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ApiError("Trials response was not valid UTF-8") from exc
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise ApiError(f"Trials API returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ApiError("Unexpected trials response shape (missing 'data' list)")
    return payload


def fetch_trials(
    *,
    force: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Opener | None = None,
    ttl: float | None = None,
) -> dict[str, Any]:
    """Return the parsed MetaForge weekly-trials payload, cached for ``ttl`` s.

    Trials change weekly, so the default TTL is one hour.
    """
    global _trials_cache
    effective_ttl = TRIALS_CACHE_TTL if ttl is None else ttl
    with _trials_lock:
        cached = _trials_cache
    if not force and cached is not None and (time.monotonic() - cached[0]) < effective_ttl:
        return cached[1]

    fetch = opener or _http_get
    try:
        raw = fetch(TRIALS_URL, timeout)
    except ApiError:
        raise
    except TimeoutError as exc:
        raise ApiError("Request timed out") from exc
    except OSError as exc:
        raise ApiError(f"Network error: {exc}") from exc

    payload = _parse_trials_payload(raw)
    with _trials_lock:
        _trials_cache = (time.monotonic(), payload)
    return payload
