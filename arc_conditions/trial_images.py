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


SCORE_SEARCH_TOP = 0.50
SCORE_SEARCH_BOTTOM = 0.92
SCORE_SEARCH_LEFT = 0.25
SCORE_SEARCH_RIGHT = 0.75
SCORE_MIN_WIDTH = 8
SCORE_MAX_WIDTH = 34
SCORE_MIN_HEIGHT = 16
SCORE_MAX_HEIGHT = 44
SCORE_MIN_PIXELS = 40
SCORE_FILL_FALLBACK = (250, 242, 228)
SCORE_TEXT_FILL = (26, 23, 22)
SCORE_FONT_CANDIDATES = (
    "/usr/share/fonts/TTF/DejaVuSansCondensed-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansCondensed-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
)


def _is_cream(colour: tuple[int, int, int]) -> bool:
    red, green, blue = colour
    return red > 205 and green > 195 and blue > 170 and (red - blue) >= 8


def find_score_box(image: Any) -> tuple[int, int, int, int] | None:
    """Locate the score glyph (“0”) in a trial artwork; returns (x0, y0, x1, y1).

    MetaForge trial cards draw the score as a cream slashed zero over the
    artwork photo; its position varies between cards, so it is detected by
    looking for a cream-coloured connected component of glyph-ish size inside
    the lower photo area.
    """
    rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = rgb.load()
    top = int(height * SCORE_SEARCH_TOP)
    bottom = int(height * SCORE_SEARCH_BOTTOM)
    left = int(width * SCORE_SEARCH_LEFT)
    right = int(width * SCORE_SEARCH_RIGHT)
    seen: set[tuple[int, int]] = set()
    best: tuple[int, tuple[int, int, int, int]] | None = None
    for y in range(top, bottom):
        for x in range(left, right):
            if (x, y) in seen or not _is_cream(pixels[x, y]):
                continue
            stack = [(x, y)]
            seen.add((x, y))
            points: list[tuple[int, int]] = []
            while stack:
                cx, cy = stack.pop()
                points.append((cx, cy))
                for nx, ny in (
                    (cx + 1, cy),
                    (cx - 1, cy),
                    (cx, cy + 1),
                    (cx, cy - 1),
                    (cx + 1, cy + 1),
                    (cx - 1, cy - 1),
                    (cx + 1, cy - 1),
                    (cx - 1, cy + 1),
                ):
                    if not (0 <= nx < width and 0 <= ny < height):
                        continue
                    if (nx, ny) in seen or not _is_cream(pixels[nx, ny]):
                        continue
                    seen.add((nx, ny))
                    stack.append((nx, ny))
            xs = [point[0] for point in points]
            ys = [point[1] for point in points]
            box_width = max(xs) - min(xs) + 1
            box_height = max(ys) - min(ys) + 1
            if not (
                SCORE_MIN_WIDTH <= box_width <= SCORE_MAX_WIDTH
                and SCORE_MIN_HEIGHT <= box_height <= SCORE_MAX_HEIGHT
                and 0.35 <= box_width / box_height <= 0.95
                and len(points) >= SCORE_MIN_PIXELS
            ):
                continue
            if best is None or len(points) > best[0]:
                best = (len(points), (min(xs), min(ys), max(xs), max(ys)))
    return best[1] if best is not None else None


def find_score_font(size: int) -> Any | None:
    """Best-effort bold condensed font used to draw the score digits."""
    try:
        from PIL import ImageFont
    except Exception:  # noqa: BLE001
        return None
    for candidate in SCORE_FONT_CANDIDATES:
        if not Path(candidate).exists():
            continue
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:  # noqa: BLE001
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()
    except Exception:  # noqa: BLE001
        return None


def compose_score(image: Any, points: int) -> Any:
    """Return ``image`` with ``points`` drawn over the artwork’s score glyph.

    ``points <= 0`` (or an artwork without a detectable score glyph) returns
    the image unchanged — the art already shows “0”.
    """
    try:
        value = int(points)
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return image
    try:
        from PIL import ImageDraw
    except Exception:  # noqa: BLE001
        return image
    box = find_score_box(image)
    if box is None:
        return image
    x0, y0, x1, y1 = box
    centre_x = (x0 + x1) / 2
    centre_y = (y0 + y1) / 2
    rgb = image.convert("RGB")
    rgb_pixels = rgb.load()
    glyph_pixels = [
        rgb_pixels[x, y]
        for y in range(y0, y1 + 1)
        for x in range(x0, x1 + 1)
        if rgb_pixels[x, y][0] > 205 and rgb_pixels[x, y][2] > 170
    ]
    if glyph_pixels:
        fill = tuple(
            sum(colour[index] for colour in glyph_pixels) // len(glyph_pixels)
            for index in range(3)
        )
    else:
        fill = SCORE_FILL_FALLBACK
    glyph_height = y1 - y0 + 1
    font_size = max(10, int(round(glyph_height * 0.86)))
    font = find_score_font(font_size)
    if font is None:
        return image
    text = str(value)
    working = image.copy()
    draw = ImageDraw.Draw(working)
    try:
        text_box = draw.textbbox((0, 0), text, font=font)
        text_width = text_box[2] - text_box[0]
        text_height = text_box[3] - text_box[1]
    except Exception:  # noqa: BLE001
        text_width = int(font_size * 0.6 * len(text))
        text_height = font_size
    pad_x = max(6, int(glyph_height * 0.3))
    pad_y = max(4, int(glyph_height * 0.18))
    capsule_width = max(text_width + pad_x * 2, (x1 - x0 + 1) + 8)
    capsule_height = max(text_height + pad_y * 2, glyph_height + 4)
    left = centre_x - capsule_width / 2
    top = centre_y - capsule_height / 2
    draw.rounded_rectangle(
        (left, top, left + capsule_width, top + capsule_height),
        radius=capsule_height / 2,
        fill=fill,
    )
    try:
        draw.text(
            (centre_x, centre_y), text, font=font, fill=SCORE_TEXT_FILL, anchor="mm"
        )
    except Exception:  # noqa: BLE001
        draw.text((left + pad_x, top + pad_y), text, font=font, fill=SCORE_TEXT_FILL)
    return working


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

    def get_scored(self, url: str, size: tuple[int, int], points: int) -> Any:
        """PhotoImage of ``url`` at most ``size`` with ``points`` drawn over the “0”."""
        if not url:
            return None
        key = ("scored", url, int(size[0]), int(size[1]), int(points))
        cached = self._refs.get(key)
        if cached is not None:
            return cached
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
            with Image.open(path) as source:
                image = source.convert("RGBA")
                image = compose_score(image, points)
                image.thumbnail((key[2], key[3]), Image.LANCZOS)
                photo = ImageTk.PhotoImage(image)
        except Exception:  # noqa: BLE001
            return None
        if len(self._refs) > 80:
            self._refs.clear()
        self._refs[key] = photo
        return photo

    def clear(self) -> None:
        self._refs.clear()
