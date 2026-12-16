"""Trial thumbnail download/cache and optional Pillow-backed loading.

MetaForge serves trial images as WebP, which Tk's own PhotoImage cannot read.
When Pillow (with WebP support) is installed the app thumbnails them with it;
without Pillow everything else keeps working and the UI falls back to text.
"""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable

from . import store

USER_AGENT = "arcraiders-conditions-viewer/1.0"

ImageOpener = Callable[[str, float], bytes]


def images_dir() -> Path:
    return store.cache_dir() / "trial-images"


def cache_file(url: str, directory: Path | str | None = None) -> Path:
    """Deterministic cache path for one image URL."""
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    base = Path(directory) if directory is not None else images_dir()
    return base / f"{digest}.webp"


def _http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def download_missing(
    urls: Iterable[str],
    *,
    directory: Path | str | None = None,
    opener: ImageOpener | None = None,
    timeout: float = 15.0,
) -> list[str]:
    """Fetch trial images that are not cached yet; returns the URLs downloaded."""
    base = Path(directory) if directory is not None else images_dir()
    fetch = opener or _http_get
    downloaded: list[str] = []
    for url in dict.fromkeys(url for url in urls if isinstance(url, str) and url.startswith("http")):
        target = cache_file(url, base)
        try:
            if target.exists() and target.stat().st_size > 0:
                continue
            data = fetch(url, timeout)
            if not data:
                continue
            base.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".tmp")
            temp.write_bytes(data)
            temp.replace(target)
            downloaded.append(url)
        except Exception:  # noqa: BLE001 - image fetching is best effort
            continue
    return downloaded


def pillow_available() -> bool:
    """Whether Pillow with WebP decoding and ImageTk can be imported."""
    try:
        from PIL import Image, ImageTk  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


class PhotoCache:
    """Keeps Tk thumbnails alive; returns ``None`` when unavailable."""

    def __init__(self, directory: Path | str | None = None) -> None:
        self._directory = Path(directory) if directory is not None else None
        self._refs: dict[tuple[str, int, int], Any] = {}

    def path_for(self, url: str) -> Path:
        return cache_file(url, self._directory)

    def get(self, url: str, size: tuple[int, int]) -> Any:
        """Return a ``PhotoImage`` for ``url`` at most ``size`` (w, h), or None."""
        if not url:
            return None
        key = (url, int(size[0]), int(size[1]))
        if key in self._refs:
            return self._refs[key]
        path = self.path_for(url)
        try:
            if not path.exists() or path.stat().st_size == 0:
                return None
        except OSError:
            return None
        try:
            from PIL import Image, ImageTk
        except Exception:  # noqa: BLE001
            return None
        try:
            with Image.open(path) as image:
                converted = image.convert("RGBA")
                converted.thumbnail((key[1], key[2]), Image.LANCZOS)
                photo = ImageTk.PhotoImage(converted)
        except Exception:  # noqa: BLE001
            return None
        self._refs[key] = photo
        return photo

    def clear(self) -> None:
        self._refs.clear()
