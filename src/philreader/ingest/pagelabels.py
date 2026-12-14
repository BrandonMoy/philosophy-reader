"""Printed page numbers (research R3b, FR-006).

1. Use the PDF's page labels when they are defined (``labels``).
2. Otherwise infer them from the removed running elements: a numeric (arabic or roman) token whose
   value rises by 1 per page with a constant offset across at least 5 consecutive pages; the
   mapping is then extended to every page (``inferred``).
3. Otherwise fall back to the 1-based file index (``file_index``) with a recorded warning, which
   the UI announces (US6-4).
"""

from __future__ import annotations

import re
from typing import Any

MIN_RUN = 5
_ROMAN = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
_TOKEN_RE = re.compile(r"\b(\d{1,4}|[ivxlcdm]{1,8})\b", re.IGNORECASE)


def roman(n: int) -> str:
    out = ""
    for value, sym in _ROMAN:
        while n >= value:
            out += sym
            n -= value
    return out


def from_roman(s: str) -> int | None:
    s = s.lower()
    total, i = 0, 0
    for value, sym in _ROMAN:
        while s.startswith(sym, i):
            total += value
            i += len(sym)
    return total if i == len(s) and total > 0 and roman(total) == s else None


_LOOKALIKE = str.maketrans({"l": "1", "I": "1", "|": "1", "!": "1", "O": "0", "o": "0", "S": "5", "s": "5", "B": "8"})
_FOLIO_RE = re.compile(r"(?<![\w])([0-9lIOoSsB|!]{1,4}(?: [0-9]{1,3})?)(?![\w])")
WINDOW = 8
NEEDED = 5


def normalize_folio(token: str) -> int | None:
    """An OCR-damaged arabic folio as a number: ``1 34``, ``l34``, ``I34`` and ``S1`` read as 134, 134, 134, 51.

    Only tokens that contain a real digit are repaired, so a lone ``l`` or ``I`` stays a roman numeral."""
    compact = token.replace(" ", "")
    if not any(ch.isdigit() for ch in compact) or not compact:
        return None
    fixed = compact.translate(_LOOKALIKE)
    return int(fixed) if fixed.isdigit() and 0 < int(fixed) < 10000 else None


def _candidates(removed: list[dict[str, Any]]) -> dict[int, list[tuple[str, int]]]:
    by_page: dict[int, list[tuple[str, int]]] = {}
    for r in removed:
        if r.get("reason") not in (None, "page_number", "running_header_footer"):
            continue  # margin numbers (another edition's pagination) and OCR specks are not page numbers
        for tok in _FOLIO_RE.findall(r["text"]):
            n = normalize_folio(tok)
            if n is not None:
                by_page.setdefault(r["page_index"], []).append(("arabic", n))
        for tok in re.findall(r"\b[ivxlcdm]{1,8}\b", r["text"], re.IGNORECASE):
            v = from_roman(tok)
            if v is not None:
                by_page.setdefault(r["page_index"], []).append(("roman", v))
    return by_page


def infer(n_pages: int, removed: list[dict[str, Any]]) -> list[str | None] | None:
    """A constant offset is accepted when at least 5 pages of some window of 8 agree; every page then gets a label."""
    by_page = _candidates(removed)
    best: tuple[int, str, int] | None = None  # (agreeing pages, style, offset)
    width = min(WINDOW, n_pages)
    for style in ("arabic", "roman"):
        offsets = {v - p for p, vals in by_page.items() for s, v in vals if s == style}
        for off in offsets:
            hit = [any(s == style and v - p == off for s, v in by_page.get(p, [])) for p in range(n_pages)]
            top = max((sum(hit[i:i + width]) for i in range(0, n_pages - width + 1)), default=0)
            if top >= NEEDED and (best is None or sum(hit) > best[0]):
                best = (sum(hit), style, off)
    if best is None:
        return None
    _, style, off = best
    labels: list[str | None] = []
    for p in range(n_pages):
        v = p + off
        labels.append(None if v < 1 else (str(v) if style == "arabic" else roman(v)))
    return labels


def assign_labels(pages: list[dict[str, Any]], removed: list[dict[str, Any]]) -> tuple[str, list[str | None], list[str]]:
    labels = [p.get("label") or None for p in pages]
    if any(labels):
        return "labels", labels, []
    inferred = infer(len(pages), removed)
    if inferred is not None:
        return "inferred", inferred, []
    return "file_index", [None] * len(pages), ["page_numbering_fallback"]
