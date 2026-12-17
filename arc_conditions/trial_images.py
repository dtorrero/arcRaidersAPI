"""Trial thumbnail download/cache and optional Pillow-backed loading.

MetaForge serves trial images as WebP, which Tk's own PhotoImage cannot read.
When Pillow (with WebP support) is installed the app thumbnails them with it;
without Pillow everything else keeps working and the UI falls back to text.
"""

from __future__ import annotations

import hashlib
import math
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
# The artwork’s printed “0” is a cream monoline slashed zero drawn in a 16×27
# cell (thick rounded strokes, ~4 px thick, rounded caps/joins).  Scores are
# rendered as the same stroke-built digits so they sit directly on the photo
# once the printed glyph has been erased — no capsule, no font file.
SCORE_GLYPH_WIDTH = 16
SCORE_GLYPH_HEIGHT = 27
SCORE_DIGIT_ADVANCE = 19
SCORE_DIGIT_STROKE = 4.0
SCORE_DIGIT_SUPERSAMPLE = 8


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


def _arc_points(
    cx: float, cy: float, rx: float, ry: float, start: float, end: float, steps: int = 48
) -> list[tuple[float, float]]:
    """Sample an ellipse arc; angles in degrees, 0 = east, 90 = south."""
    points: list[tuple[float, float]] = []
    for index in range(steps + 1):
        angle = math.radians(start + (end - start) * index / steps)
        points.append((cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
    return points


def _bezier_points(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 40,
) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for index in range(steps + 1):
        u = index / steps
        a = (1 - u) ** 3
        b = 3 * (1 - u) ** 2 * u
        c = 3 * (1 - u) * u * u
        d = u ** 3
        points.append(
            (
                a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
            )
        )
    return points


def _rounded_rect_points(
    x0: float, y0: float, x1: float, y1: float, radius: float, steps: int = 12
) -> list[tuple[float, float]]:
    """Closed centre-line loop of a rounded rectangle."""
    return (
        _arc_points(x1 - radius, y0 + radius, radius, radius, -90, 0, steps)
        + _arc_points(x1 - radius, y1 - radius, radius, radius, 0, 90, steps)
        + _arc_points(x0 + radius, y1 - radius, radius, radius, 90, 180, steps)
        + _arc_points(x0 + radius, y0 + radius, radius, radius, 180, 270, steps)
        + _arc_points(x1 - radius, y0 + radius, radius, radius, -90, 0, 4)
    )


def _digit_strokes(
    char: str, stroke: float = SCORE_DIGIT_STROKE
) -> list[tuple[list[tuple[float, float]], float]]:
    """Centre-line strokes for one digit in the artwork’s 16×27 glyph cell.

    Every digit spans the full 27 px outer height (like the printed “0”):
    centre-lines run from ``stroke / 2`` to ``27 - stroke / 2``.  Shapes follow
    the squarish rounded style of the card artwork: flat-top 2/3/5/7,
    rounded-rectangle bowls for 6/8/9, slashed zero.
    """
    half = stroke / 2
    top = half
    bottom = 27 - half
    if char == "0":
        ring = _rounded_rect_points(half, half, 16 - half, 27 - half, 6 - half)
        slash = [(5.0, 20.6), (11.0, 6.2)]
        return [(ring, stroke), (slash, stroke * 0.9)]
    if char == "1":
        return [
            ([(9.2, top + 0.2), (9.2, bottom)], stroke),
            ([(4.2, 8.4), (9.2, top + 0.6)], stroke),
        ]
    if char == "2":
        return [
            (_arc_points(8, 6.5, 6.0, 4.5, 180, 360), stroke),
            ([(14.0, 6.5), (2.0, bottom)], stroke),
            ([(2.0, bottom), (14.0, bottom)], stroke),
        ]
    if char == "3":
        return [
            ([(2.8, top), (13.2, top), (7.9, 10.8)], stroke),
            (_arc_points(7.9, 17.6, 6.1, 7.4, -90, 140), stroke),
        ]
    if char == "4":
        return [
            ([(11.4, top), (11.4, bottom)], stroke),
            ([(2.4, 16.6), (14.0, 16.6)], stroke),
            ([(11.4, top + 0.2), (2.4, 16.6)], stroke),
        ]
    if char == "5":
        return [
            ([(13.2, top), (3.8, top), (3.8, 11.4), (7.9, 11.4)], stroke),
            (_arc_points(7.9, 18.2, 6.1, 6.8, -90, 140), stroke),
        ]
    if char == "6":
        bowl = _rounded_rect_points(2.0, 12.4, 14.0, bottom, 4.2)
        hook = _bezier_points((13.4, top + 0.5), (8.0, top - 0.5), (2.0, 3.0), (2.0, 9.6))
        return [(hook + [(2.0, 16.0)], stroke), (bowl, stroke)]
    if char == "7":
        return [([(2.6, top), (13.4, top), (6.4, bottom)], stroke)]
    if char == "8":
        return [
            (_rounded_rect_points(2.6, top, 13.4, 12.8, 3.6), stroke),
            (_rounded_rect_points(2.0, 13.4, 14.0, bottom, 4.0), stroke),
        ]
    if char == "9":
        bowl = _rounded_rect_points(2.0, top, 14.0, 14.6, 4.2)
        tail = _bezier_points((14.0, 10.0), (14.0, 21.2), (11.4, bottom), (4.4, bottom))
        return [(bowl, stroke), (tail, stroke)]
    return []


def render_score_digits(
    text: str, height: int, fill: tuple[int, int, int]
) -> Any:
    """Render ``text`` as monoline digits matching the artwork’s printed “0”.

    Returns a transparent RGBA image ``height`` pixels tall (the detected glyph
    height) and as wide as the digits need; strokes are supersampled and
    downscaled for smooth rounded caps and joins.
    """
    from PIL import Image, ImageDraw

    height = max(SCORE_GLYPH_HEIGHT // 2, int(height))
    scale = height / SCORE_GLYPH_HEIGHT
    unit = scale * SCORE_DIGIT_SUPERSAMPLE
    cell_width = max(1, (len(text) - 1) * SCORE_DIGIT_ADVANCE + SCORE_GLYPH_WIDTH)
    canvas = Image.new(
        "RGBA",
        (
            max(1, int(round(cell_width * unit))),
            max(1, int(round(height * SCORE_DIGIT_SUPERSAMPLE))),
        ),
        (0, 0, 0, 0),
    )
    draw = ImageDraw.Draw(canvas)
    colour = (int(fill[0]), int(fill[1]), int(fill[2]), 255)
    for index, char in enumerate(text):
        offset = index * SCORE_DIGIT_ADVANCE
        for points, stroke in _digit_strokes(char):
            if not points:
                continue
            path = [((offset + x) * unit, y * unit) for x, y in points]
            width = max(1, int(round(stroke * unit)))
            try:
                draw.line(path, fill=colour, width=width, joint="curve")
            except TypeError:  # Pillow without rounded joins
                draw.line(path, fill=colour, width=width)
            radius = stroke * unit / 2
            for ex, ey in (path[0], path[-1]):
                draw.ellipse((ex - radius, ey - radius, ex + radius, ey + radius), fill=colour)
    return canvas.resize(
        (max(1, int(round(cell_width * scale))), height), Image.LANCZOS
    )


def _score_glyph_mask(rgb: Any, box: tuple[int, int, int, int]) -> Any:
    """Mask of the printed cream glyph (plus its antialiased halo)."""
    from PIL import Image, ImageFilter

    width, height = rgb.size
    x0, y0, x1, y1 = box
    pad = 2
    left = max(0, x0 - pad)
    right = min(width - 1, x1 + pad)
    top = max(0, y0 - pad)
    bottom = min(height - 1, y1 + pad)
    pixels = rgb.load()
    mask = Image.new("L", (width, height), 0)
    mask_pixels = mask.load()

    def halo(colour: tuple[int, int, int]) -> bool:
        red, green, blue = colour
        return red > 150 and green > 140 and blue > 115 and (red - blue) >= 4

    stack: list[tuple[int, int]] = []
    for y in range(top, bottom + 1):
        for x in range(left, right + 1):
            if _is_cream(pixels[x, y]):
                mask_pixels[x, y] = 255
                stack.append((x, y))
    if not stack:
        # A repainted card with a softer glyph: seed from any halo pixel.
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                if halo(pixels[x, y]):
                    mask_pixels[x, y] = 255
                    stack.append((x, y))
    while stack:
        cx, cy = stack.pop()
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
            if nx < left or nx > right or ny < top or ny > bottom:
                continue
            if mask_pixels[nx, ny]:
                continue
            if halo(pixels[nx, ny]):
                mask_pixels[nx, ny] = 255
                stack.append((nx, ny))
    return mask.filter(ImageFilter.MaxFilter(3))


def _inpaint_masked(rgb: Any, mask: Any) -> None:
    """Fill masked pixels in ``rgb`` from the photo around them.

    Each masked run is interpolated between the unmasked pixels on either
    side, once per row and once per column; the two passes are averaged and a
    light blur is applied to the filled pixels only, so the repair blends into
    the surrounding photo without touching the rest of the image.
    """
    from PIL import ImageFilter

    bounds = mask.getbbox()
    if bounds is None:
        return
    mx0, my0, mx1, my1 = bounds
    width, height = rgb.size
    source = rgb.copy()
    src = source.load()
    mask_pixels = mask.load()
    horizontal: dict[tuple[int, int], tuple[int, int, int]] = {}
    for y in range(my0, my1):
        x = mx0
        while x < mx1:
            if not mask_pixels[x, y]:
                x += 1
                continue
            start = x
            while x < mx1 and mask_pixels[x, y]:
                x += 1
            end = x
            left_colour = src[start - 1, y] if start > 0 else None
            right_colour = src[end, y] if end < width else None
            if left_colour is None and right_colour is None:
                continue
            for px in range(start, end):
                if left_colour is not None and right_colour is not None:
                    ratio = (px - start + 1) / (end - start + 1)
                    horizontal[(px, y)] = tuple(
                        int(left_colour[i] * (1 - ratio) + right_colour[i] * ratio)
                        for i in range(3)
                    )
                else:
                    horizontal[(px, y)] = (
                        left_colour if left_colour is not None else right_colour
                    )
    vertical: dict[tuple[int, int], tuple[int, int, int]] = {}
    for x in range(mx0, mx1):
        y = my0
        while y < my1:
            if not mask_pixels[x, y]:
                y += 1
                continue
            start = y
            while y < my1 and mask_pixels[x, y]:
                y += 1
            end = y
            above_colour = src[x, start - 1] if start > 0 else None
            below_colour = src[x, end] if end < height else None
            if above_colour is None and below_colour is None:
                continue
            for py in range(start, end):
                if above_colour is not None and below_colour is not None:
                    ratio = (py - start + 1) / (end - start + 1)
                    vertical[(x, py)] = tuple(
                        int(above_colour[i] * (1 - ratio) + below_colour[i] * ratio)
                        for i in range(3)
                    )
                else:
                    vertical[(x, py)] = (
                        above_colour if above_colour is not None else below_colour
                    )
    target = rgb.load()
    for key, colour in horizontal.items():
        other = vertical.get(key)
        if other is not None:
            colour = tuple((colour[i] + other[i]) // 2 for i in range(3))
        target[key] = colour
    for key, colour in vertical.items():
        if key not in horizontal:
            target[key] = colour
    soft = rgb.filter(ImageFilter.GaussianBlur(0.8))
    rgb.paste(soft, (0, 0), mask)


STAR_FILL = (246, 176, 59)
STAR_COUNT = 3
# The printed stars sit at fixed spots relative to the visible card artwork
# (measured on MetaForge’s 400 px-wide template): centres at these x offsets
# from the card’s left edge, 51.5 px above its bottom edge, outer radius 18.6.
STAR_X_OFFSETS = (159.5, 199.5, 239.5)
STAR_BASELINE_OFFSET = 51.5
STAR_RADIUS = 18.6
STAR_REFERENCE_WIDTH = 400.0


def star_geometry(
    content_box: tuple[int, int, int, int],
) -> list[tuple[float, float, float]]:
    """Centres and outer radii of the three printed stars on a trial card.

    ``content_box`` is the card’s visible (alpha) bounding box; the printed
    stars scale and move with the template, so their positions are derived
    from it rather than hard-coded per template.
    """
    x0, _y0, x1, y1 = content_box
    scale = (x1 - x0) / STAR_REFERENCE_WIDTH
    centre_y = y1 - STAR_BASELINE_OFFSET * scale
    radius = STAR_RADIUS * scale
    return [(x0 + offset * scale, centre_y, radius) for offset in STAR_X_OFFSETS]


def _star_polygon(
    cx: float,
    cy: float,
    outer: float,
    inner_ratio: float = 0.48,
    round_ratio: float = 0.18,
    points: int = 5,
    steps: int = 6,
) -> list[tuple[float, float]]:
    """Rounded 5-point star outline matching the printed star silhouette."""
    vertices: list[tuple[float, float]] = []
    for index in range(points * 2):
        angle = -math.pi / 2 + index * math.pi / points
        radius = outer if index % 2 == 0 else outer * inner_ratio
        vertices.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))

    def towards(
        origin: tuple[float, float], target: tuple[float, float], distance: float
    ) -> tuple[float, float]:
        dx = target[0] - origin[0]
        dy = target[1] - origin[1]
        length = math.hypot(dx, dy) or 1.0
        return (origin[0] + dx / length * distance, origin[1] + dy / length * distance)

    outline: list[tuple[float, float]] = []
    count = len(vertices)
    cut = outer * round_ratio
    for index in range(count):
        previous = vertices[index - 1]
        current = vertices[index]
        following = vertices[(index + 1) % count]
        entry = towards(current, previous, cut)
        exit_point = towards(current, following, cut)
        for step in range(steps + 1):
            ratio = step / steps
            outline.append(
                (
                    (1 - ratio) ** 2 * entry[0]
                    + 2 * (1 - ratio) * ratio * current[0]
                    + ratio ** 2 * exit_point[0],
                    (1 - ratio) ** 2 * entry[1]
                    + 2 * (1 - ratio) * ratio * current[1]
                    + ratio ** 2 * exit_point[1],
                )
            )
    return outline


def _fill_stars(
    rgb: Any, content_box: tuple[int, int, int, int], count: int
) -> None:
    """Paint ``count`` printed stars yellow, left to right, on ``rgb``."""
    from PIL import Image, ImageDraw

    stars = star_geometry(content_box)[: max(0, min(STAR_COUNT, int(count)))]
    if not stars:
        return
    supersample = 4
    layer = Image.new(
        "RGBA",
        (rgb.width * supersample, rgb.height * supersample),
        (0, 0, 0, 0),
    )
    draw = ImageDraw.Draw(layer)
    for cx, cy, radius in stars:
        draw.polygon(
            _star_polygon(cx * supersample, cy * supersample, radius * supersample),
            fill=STAR_FILL + (255,),
        )
    layer = layer.resize(rgb.size, Image.LANCZOS)
    rgb.paste(layer, (0, 0), layer)


def compose_score(image: Any, points: int, stars: int = 0) -> Any:
    """Return ``image`` with ``points`` drawn where the artwork prints “0”.

    The printed cream “0” is detected per image, erased by inpainting the
    photo around it, and ``points`` is drawn in its place as cream monoline
    stroke digits matching the glyph’s slashed style — directly on the photo,
    no capsule or font file.  ``stars`` (0–3, one per reached trial goal) also
    paints that many of the artwork’s three printed stars yellow, left to
    right.  The artwork’s transparency is preserved: the MetaForge cards are
    RGBA with transparent cut-outs (and arbitrary RGB hidden under fully
    transparent pixels, which is blanked before detection and restored as
    transparency on the result).  ``points <= 0`` together with ``stars <= 0``
    (or an artwork without a detectable score glyph) returns the image
    unchanged — the art already shows “0”.
    """
    try:
        value = int(points)
    except (TypeError, ValueError):
        value = 0
    try:
        star_count = max(0, min(STAR_COUNT, int(stars)))
    except (TypeError, ValueError):
        star_count = 0
    if value <= 0 and star_count <= 0:
        return image
    try:
        from PIL import Image  # noqa: F401
    except Exception:  # noqa: BLE001
        return image
    rgba = image if image.mode == "RGBA" else image.convert("RGBA")
    alpha = rgba.getchannel("A")
    content_box = alpha.getbbox()
    working = rgba.convert("RGB")
    # Blank the junk RGB hidden under transparent pixels so glyph detection
    # and the photo repair never see it.
    working.paste((0, 0, 0), mask=alpha.point(lambda value: 255 if value < 8 else 0))
    drawn = False
    if value > 0:
        box = find_score_box(working)
        if box is not None:
            x0, y0, x1, y1 = box
            mask = _score_glyph_mask(working, box)
            if mask.getbbox() is not None:
                pixels = working.load()
                glyph_pixels = [
                    pixels[x, y]
                    for y in range(y0, y1 + 1)
                    for x in range(x0, x1 + 1)
                    if pixels[x, y][0] > 205 and pixels[x, y][2] > 170
                ]
                if glyph_pixels:
                    fill = tuple(
                        sum(colour[index] for colour in glyph_pixels)
                        // len(glyph_pixels)
                        for index in range(3)
                    )
                else:
                    fill = SCORE_FILL_FALLBACK
                _inpaint_masked(working, mask)
                glyph_height = y1 - y0 + 1
                digits = render_score_digits(str(value), glyph_height, fill)
                centre_x = (x0 + x1 + 1) / 2
                centre_y = (y0 + y1 + 1) / 2
                left = int(round(centre_x - digits.width / 2))
                top = int(round(centre_y - digits.height / 2))
                working.paste(digits, (left, top), digits)
                drawn = True
    if star_count > 0 and content_box is not None:
        _fill_stars(working, content_box, star_count)
        drawn = True
    if not drawn:
        return image
    if image.mode == "RGBA":
        working.putalpha(alpha)
        return working
    return working


def fit_artwork_rgba(image: Any, size: tuple[int, int]) -> Any:
    """Trim an RGBA trial card to its visible artwork and fit it into ``size``.

    MetaForge’s trial cards are 439×670 canvases whose transparent margins
    differ between templates (the map-specific cards with a header tab are
    taller), so raw thumbnails make those cards look bigger than their
    neighbours.  Cropping to the alpha bounding box and scaling the visible
    card to fit inside ``size`` (premultiplied, so transparent edges keep
    clean colours) makes every card in a row render at the same height; the
    result is an RGBA canvas of exactly ``size`` with the artwork centred.
    """
    from PIL import Image

    target_width = max(1, int(size[0]))
    target_height = max(1, int(size[1]))
    canvas = Image.new("RGBA", (target_width, target_height), (0, 0, 0, 0))
    bounds = image.getchannel("A").getbbox()
    if bounds is None:
        return canvas
    artwork = image.crop(bounds)
    artwork_width, artwork_height = artwork.size
    scale = min(target_width / artwork_width, target_height / artwork_height)
    fitted_width = min(target_width, max(1, int(round(artwork_width * scale))))
    fitted_height = min(target_height, max(1, int(round(artwork_height * scale))))
    premultiplied = artwork.convert("RGBa").resize(
        (fitted_width, fitted_height), Image.LANCZOS
    )
    fitted = premultiplied.convert("RGBA")
    left = (target_width - fitted_width) // 2
    top = (target_height - fitted_height) // 2
    canvas.paste(fitted, (left, top))
    return canvas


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
                converted = fit_artwork_rgba(image.convert("RGBA"), (key[1], key[2]))
                photo = ImageTk.PhotoImage(converted)
        except Exception:  # noqa: BLE001
            return None
        self._refs[key] = photo
        return photo

    def get_scored(
        self, url: str, size: tuple[int, int], points: int, stars: int = 0
    ) -> Any:
        """PhotoImage of ``url`` at most ``size`` with ``points`` over the “0”.

        ``stars`` (0–3) paints that many printed stars yellow.
        """
        if not url:
            return None
        try:
            star_count = max(0, min(STAR_COUNT, int(stars)))
        except (TypeError, ValueError):
            star_count = 0
        key = ("scored", url, int(size[0]), int(size[1]), int(points), star_count)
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
                image = compose_score(source.convert("RGBA"), points, stars=star_count)
                image = fit_artwork_rgba(image, (key[2], key[3]))
                photo = ImageTk.PhotoImage(image)
        except Exception:  # noqa: BLE001
            return None
        if len(self._refs) > 80:
            self._refs.clear()
        self._refs[key] = photo
        return photo

    def clear(self) -> None:
        self._refs.clear()
