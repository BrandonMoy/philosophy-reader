"""Page images for thumbnails and "view original page" (FR-024): rendered on demand from the
retained original and cached under ``pages\\<doc>\\<index>-<dpi>.png`` (regenerable, not in the DB)."""

from __future__ import annotations

import threading
from pathlib import Path

import pymupdf

from philreader.config import Config, long_path

THUMB_WIDTH_PX = 150
MIN_DPI, MAX_DPI = 20, 400
_lock = threading.Lock()


class PageNotFound(Exception):
    pass


def thumbnail_dpi(width_pt: float) -> int:
    return max(MIN_DPI, round(THUMB_WIDTH_PX / (width_pt / 72)))


def page_png(config: Config, document: dict, file_index: int, dpi: int) -> bytes:
    if not MIN_DPI <= dpi <= MAX_DPI:
        raise ValueError(f"dpi must be between {MIN_DPI} and {MAX_DPI}")
    cache = long_path(config.pages_dir / document["id"] / f"{file_index}-{dpi}.png")
    if cache.exists():
        return cache.read_bytes()
    original = long_path(config.data_dir / Path(document["original_path"]))
    with _lock:
        doc = pymupdf.open(stream=original.read_bytes(), filetype="pdf")
        try:
            if not 0 <= file_index < doc.page_count:
                raise PageNotFound(file_index)
            png = doc[file_index].get_pixmap(dpi=dpi).tobytes("png")
        finally:
            doc.close()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(png)
    return png
