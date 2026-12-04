"""
Images for the AI import (event-creator round 2): every image sent to Claude fits the API's limits.

Claude refuses an image over 8000 px on a side and reads anything with a long edge over about 1568 px at that size
anyway, so `for_claude` downscales each image to a 1568 px long edge, and cuts a very tall or wide one (ArtsGoggle's
1000x9000 block map) into up to three tiles first so its text stays legible. A file Pillow can't read goes as it is
(the API's error then drops it: scrape.service._extract).
"""

import io
import logging


logger = logging.getLogger(__name__)

LONG_EDGE = 1568   # Anthropic's recommended long edge: larger images are downscaled by the API anyway
TILE_RATIO = 2.5   # an image longer than this many times its width (or wider than its height) is tiled
MAX_TILES = 3
MAX_BYTES = 4_500_000  # under the API's 5 MB per image


def size(data: bytes) -> tuple[int, int] | None:
    """(width, height) in pixels, or None when Pillow can't read it."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            return img.size
    except Exception:  # Not logged: an unreadable image is reported by the caller (sent as it is or dropped)
        return None


def for_claude(data: bytes, mime: str) -> list[tuple[bytes, str]]:
    """[(bytes, mime)] ready for claude.image_block: the image itself when it already fits, else downscaled (and
    tiled when very long), re-encoded as JPEG (PNG for images with transparency)."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:  # Not logged: an image Pillow can't read goes as it is; the API decides
        return [(data, mime)]
    w, h = img.size
    if max(w, h) <= LONG_EDGE and len(data) <= MAX_BYTES:
        return [(data, mime)]
    tiles = [img]
    if h > w * TILE_RATIO or w > h * TILE_RATIO:
        n = min(MAX_TILES, max(2, round(max(w, h) / (min(w, h) * TILE_RATIO))))
        if h > w:
            step = -(-h // n)
            tiles = [img.crop((0, i * step, w, min(h, (i + 1) * step))) for i in range(n)]
        else:
            step = -(-w // n)
            tiles = [img.crop((i * step, 0, min(w, (i + 1) * step), h)) for i in range(n)]
    out = []
    for tile in tiles:
        tile = tile.copy()
        tile.thumbnail((LONG_EDGE, LONG_EDGE))
        buf = io.BytesIO()
        if tile.mode in ("RGBA", "LA", "P"):
            tile.save(buf, "PNG", optimize=True)
            out.append((buf.getvalue(), "image/png"))
        else:
            tile.convert("RGB").save(buf, "JPEG", quality=85)
            out.append((buf.getvalue(), "image/jpeg"))
    logger.info("Image %dx%d sent as %d part(s) of at most %d px", w, h, len(out), LONG_EDGE)
    return out
