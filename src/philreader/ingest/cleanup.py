"""Deterministic cleanup rules (research R3a): running elements, footnotes, paragraphs, hyphenation.

Removed elements and every hyphenation decision are recorded, so nothing is lost and the
classification can be reproduced. Only line-break hyphens are touched; the author's words are
never changed.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Any

BAND = 0.08                     # top/bottom 8 % of the page
WINDOW = 10                     # pages
REPEAT_SHARE = 0.30
TERMINAL = ".?!:;”\"’')]"
_DIGITS_RE = re.compile(r"\d+")
_ROMAN_TOKEN_RE = re.compile(r"\b[ivxlcdm]+\b", re.IGNORECASE)
_LONE_NUMBER_RE = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,8})$", re.IGNORECASE)
_NOTE_MARKER_RE = re.compile(r"^(?:\d{1,3}[\s.)]|[*†‡§¶])")
_HYPHEN_END_RE = re.compile(r"([^\W\d_]+)-$")


@dataclass
class Line:
    page: int
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool


@dataclass
class RawBlock:
    kind: str
    lines: list[Line]
    text: str = ""
    joins: list[dict[str, Any]] = field(default_factory=list)
    page_breaks: list[dict[str, int]] = field(default_factory=list)

    @property
    def page_index(self) -> int:
        return self.lines[0].page

    @property
    def y(self) -> float:
        return self.lines[0].y0


# --- running headers/footers and page numbers ----------------------------------------------------

def _norm(text: str) -> str:
    t = _DIGITS_RE.sub("#", text.strip().lower())
    t = _ROMAN_TOKEN_RE.sub("#", t)
    return re.sub(r"\s+", " ", t)


def _in_band(line: Line, height: float) -> bool:
    return line.y0 < BAND * height or line.y1 > (1 - BAND) * height


def classify_running(pages: list[list[Line]], heights: list[float]) -> tuple[list[list[Line]], list[dict[str, Any]]]:
    n = len(pages)
    band_norms: list[set[str]] = [{_norm(l.text) for l in p if _in_band(l, heights[i])} for i, p in enumerate(pages)]
    kept: list[list[Line]] = []
    removed: list[dict[str, Any]] = []
    for i, p in enumerate(pages):
        lo, hi = max(0, i - WINDOW // 2), min(n, i + WINDOW // 2)
        if hi - lo < WINDOW:
            lo, hi = max(0, min(lo, n - WINDOW)), min(n, max(hi, WINDOW))
        window = range(lo, hi)
        out = []
        for l in p:
            reason = None
            if _in_band(l, heights[i]):
                if _LONE_NUMBER_RE.match(l.text.strip()):
                    reason = "page_number"
                else:
                    norm = _norm(l.text)
                    count = sum(1 for j in window if norm in band_norms[j])
                    if count >= 2 and count >= REPEAT_SHARE * len(window):
                        reason = "running_header_footer"
            if reason:
                removed.append({"page_index": l.page, "bbox": [round(l.x0, 1), round(l.y0, 1), round(l.x1, 1),
                                                               round(l.y1, 1)], "text": l.text, "reason": reason})
            else:
                out.append(l)
        kept.append(out)
    return kept, removed


# --- footnotes ---------------------------------------------------------------------------------

def split_footnotes(lines: list[Line], rules: list[float], height: float,
                    body_size: float) -> tuple[list[Line], list[list[Line]]]:
    """Lines below a horizontal rule in the lower half, or small-type marker lines in the bottom
    band, become footnotes (grouped one note per marker)."""
    rule_y = min((y for y in rules if y > height * 0.5), default=None)
    body, note_lines = [], []
    for l in lines:
        below_rule = rule_y is not None and l.y0 >= rule_y - 1
        small_bottom = (l.y1 > (1 - 0.25) * height and l.size <= body_size - 1.5
                        and bool(_NOTE_MARKER_RE.match(l.text.strip())))
        if below_rule or small_bottom or (note_lines and l.size <= body_size - 1.5 and l.y0 > note_lines[-1].y0):
            note_lines.append(l)
        else:
            body.append(l)
    notes: list[list[Line]] = []
    for l in note_lines:
        if not notes or _NOTE_MARKER_RE.match(l.text.strip()):
            notes.append([l])
        else:
            notes[-1].append(l)
    return body, notes


# --- line joining and hyphenation -------------------------------------------------------------

def join_lines(lines: list[Line], document_text: str) -> tuple[str, list[dict[str, Any]], list[dict[str, int]]]:
    """Join a block's lines. A line-final ``-`` after letters followed by a lowercase start is
    joined, unless the hyphenated form occurs elsewhere in the document (then the hyphen is kept).
    Returns text, hyphenation decisions, and page-break offsets."""
    text = ""
    joins: list[dict[str, Any]] = []
    breaks: list[dict[str, int]] = []
    prev: Line | None = None
    for line in lines:
        t = line.text.strip()
        if prev is None:
            text = t
        else:
            m = _HYPHEN_END_RE.search(text)
            first = t.split(" ", 1)[0]
            if m and first[:1].islower():
                head = m.group(1)
                tail = re.match(r"[^\W\d_]+", first)
                tail_word = tail.group(0) if tail else first
                hyphenated = f"{head}-{tail_word}"
                keep = re.search(r"(?<![\w-])" + re.escape(hyphenated) + r"(?![\w])", document_text) is not None
                offset = len(text) - 1
                if keep:
                    joined_text = text + t
                    joins.append({"offset": offset - len(head), "original": f"{head}-\n{tail_word}",
                                  "joined": hyphenated, "rule": "kept_hyphen"})
                else:
                    joined_text = text[:-1] + t
                    joins.append({"offset": offset - len(head), "original": f"{head}-\n{tail_word}",
                                  "joined": head + tail_word, "rule": "joined"})
                if line.page != prev.page:
                    breaks.append({"offset": len(text) - (0 if keep else 1), "page_index": line.page})
                text = joined_text
            else:
                if line.page != prev.page:
                    breaks.append({"offset": len(text) + 1, "page_index": line.page})
                text = text + " " + t
        prev = line
    return text, joins, breaks


# --- paragraphs ---------------------------------------------------------------------------------

def _median_gap(pages: list[list[Line]], body_size: float) -> float:
    gaps = []
    for p in pages:
        for a, b in zip(p, p[1:]):
            if abs(a.size - body_size) < 0.6 and abs(b.size - body_size) < 0.6 and b.y0 > a.y0:
                gaps.append(b.y0 - a.y0)
    return statistics.median_low(gaps) if gaps else body_size * 1.3


def is_heading_line(l: Line, body_size: float) -> bool:
    return l.size >= body_size + 1.5 or (l.bold and l.size >= body_size + 0.4)


def build_blocks(pages: list[list[Line]], *, body_size: float, left: float,
                 document_text: str = "") -> list[RawBlock]:
    gap = _median_gap(pages, body_size)
    indent_min = left + 0.6 * body_size
    blocks: list[RawBlock] = []
    cur: RawBlock | None = None
    for p in pages:
        first_on_page = True
        for l in p:
            kind = "heading" if is_heading_line(l, body_size) else "paragraph"
            new = cur is None or kind != cur.kind
            if not new:
                last = cur.lines[-1]
                if kind == "heading":
                    new = abs(l.size - last.size) > 0.5 or l.page != last.page
                elif first_on_page:
                    new = l.x0 > indent_min  # a page break continues the paragraph unless indented
                else:
                    new = (l.x0 > indent_min or abs(l.size - last.size) > 0.6
                           or (l.y0 - last.y0) > 1.4 * gap)
            if new:
                cur = RawBlock(kind=kind, lines=[l])
                blocks.append(cur)
            else:
                cur.lines.append(l)
            first_on_page = False
    for b in blocks:
        b.text, b.joins, b.page_breaks = join_lines(b.lines, document_text)
    return blocks


def body_metrics(pages: list[list[Line]]) -> tuple[float, float]:
    """Body font size (weighted by characters) and left margin (most common line start)."""
    sizes: dict[float, int] = {}
    starts: dict[int, int] = {}
    for p in pages:
        for l in p:
            sizes[round(l.size, 1)] = sizes.get(round(l.size, 1), 0) + len(l.text)
            starts[round(l.x0)] = starts.get(round(l.x0), 0) + 1
    body = max(sizes, key=sizes.get) if sizes else 10.0
    left = min(starts, key=lambda x: (-starts[x], x)) if starts else 0.0
    return body, float(left)
