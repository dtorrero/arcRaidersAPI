"""Update check against the project's GitHub Releases.

Only the Windows bundle is distributed as a release, so the in-app notice is
enabled on Windows builds (``check_enabled``).  All network access happens in
a background thread from the UI and any failure simply yields no notice.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from . import __version__

GITHUB_REPO = "dtorrero/arcRaidersAPI"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"
USER_AGENT = "arcraiders-conditions-viewer/1.0"

ReleaseOpener = Callable[[str, float], Any]


@dataclass(frozen=True)
class UpdateInfo:
    """A published release that may be newer than the running app."""

    version: str
    tag: str
    page_url: str
    download_url: str | None


def current_version() -> str:
    return __version__


def check_enabled(platform: str | None = None) -> bool:
    """Update notices target the Windows bundle (the only packaged release)."""
    return (sys.platform if platform is None else platform).startswith("win")


def parse_version(text: str) -> tuple[int, ...]:
    """``"v1.2.3"`` → ``(1, 2, 3)``; trailing suffixes are ignored."""
    parts = re.findall(r"\d+", str(text))
    return tuple(int(part) for part in parts)


def is_newer(latest: str, current: str) -> bool:
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    if not latest_parts or not current_parts:
        return False
    length = max(len(latest_parts), len(current_parts))
    latest_padded = latest_parts + (0,) * (length - len(latest_parts))
    current_padded = current_parts + (0,) * (length - len(current_parts))
    return latest_padded > current_padded


def _http_get_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _pick_download_url(assets: Any) -> str | None:
    if not isinstance(assets, list):
        return None
    fallback: str | None = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        url = asset.get("browser_download_url")
        name = str(asset.get("name") or "")
        if isinstance(url, str) and url.lower().endswith(".exe"):
            if "setup" in name.lower():
                return url
            if fallback is None:
                fallback = url
    return fallback


def fetch_latest_release(
    opener: ReleaseOpener | None = None, timeout: float = 10.0
) -> UpdateInfo | None:
    """Return the latest GitHub release, or ``None`` when unavailable."""
    fetch = opener or _http_get_json
    try:
        payload = fetch(RELEASES_API_URL, timeout)
    except Exception:  # noqa: BLE001 - update checks must never break the app
        return None
    if not isinstance(payload, dict):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    version = tag.lstrip("vV")
    if not version or not parse_version(version):
        return None
    page_url = payload.get("html_url")
    if not isinstance(page_url, str) or not page_url:
        page_url = RELEASES_PAGE_URL
    return UpdateInfo(
        version=version,
        tag=tag,
        page_url=page_url,
        download_url=_pick_download_url(payload.get("assets")),
    )
