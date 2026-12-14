"""Deterministic cleanup rules (research R3a): spreads, running elements, footnotes, paragraphs,
hyphenation.

Removed elements and every hyphenation decision are recorded, so nothing is lost and the
classification can be reproduced. Only line-break hyphens are touched; the author's words are
never changed. Everything else here only orders and groups lines.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field, replace
from typing import Any

BAND = 0.08                     # top/bottom 8 % of the page
WINDOW = 10                     # sheets (file pages)
REPEAT_SHARE = 0.30
TERMINAL = ".?!:;”\"’')]"
_DIGITS_RE = re.compile(r"\d+")
_ROMAN_TOKEN_RE = re.compile(r"\b[ivxlcdm]+\b", re.IGNORECASE)
_LONE_NUMBER_RE = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,8})$", re.IGNORECASE)
_MARGIN_PAGINATION_RE = re.compile(r"^(?:[A-Za-z]{1,3}\.?\s*)?\d{1,4}[a-z]?$")
_NOTE_MARKER_RE = re.compile(r"^(?:\d{1,3}[\s.)]|[*†‡§¶])")
# OCR misreadings of note markers ("l"/"I" for 1, "Z" for 2, "S"/"s" for 5 or 2, "~" for a dagger
# or a damaged digit). Only trusted on the first line of an indented note in small type.
_OCR_MARKER_RE = re.compile(r"^(?:\d{1,3}|[lZzSs~*†‡])(?=[\s.)'‘’\"“]|$)")
_HYPHEN_END_RE = re.compile(r"([^\W\d_]+)-$")
# A line that is only one or two specks of punctuation (OCR noise from dust on the scan).
_NOISE_RE = re.compile(r"^[.,'’‘`\"“”:;~]{1,2}$")

# Two-page spreads (two book pages scanned side by side on one landscape sheet).
SPREAD_MIN_ASPECT = 1.10        # width / height
GUTTER_ZONE = (0.40, 0.60)      # where the gutter may lie, as a share of the sheet width
GUTTER_MIN_WIDTH = 0.02         # empty band at least 2 % of the sheet width (~15 pt on a 760 pt sheet)
GUTTER_MAX_CROSS = 0.01         # at most 1 line in 100 may cross the band
CORNER_BAND = 0.10              # top/bottom 10 % of the sheet for repeated page numbers/headers
HALF_MIN_LINES = 3
HALF_MIN_SHARE = 0.10           # each half holds at least 10 % of the sheet's characters
SAME_SIZE_TOL = 0.02            # sheets within 2 % of the confirmed spreads' size (scans vary by a few pt)


@dataclass
class Line:
    page: int                   # file page index (never a logical page)
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    half: int = 0               # 0 = whole page or left half of a spread, 1 = right half
    italics: tuple[str, ...] = ()   # italic runs in the line, in order
    italic_start: bool = False      # the line begins, or ends, inside an italic run
    italic_end: bool = False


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


# --- two-page spreads --------------------------------------------------------------------------

@dataclass
class SheetLayout:
    landscape: bool
    gutter: float | None        # x of an empty vertical band near the middle, if any
    both_halves: bool           # text on both sides of the gutter
    corners: bool               # page numbers or the same header in both top/bottom corners


def _crossing(lines: list[Line], x: float) -> int:
    return sum(1 for l in lines if l.x0 < x < l.x1)


def _allowed_crossings(lines: list[Line]) -> int:
    return int(len(lines) * GUTTER_MAX_CROSS)


def _find_gutter(lines: list[Line], width: float) -> float | None:
    """Centre of the widest band in the middle zone that (almost) no line crosses."""
    if not lines:
        return None
    allowed = _allowed_crossings(lines)
    lo, hi = int(GUTTER_ZONE[0] * width), int(GUTTER_ZONE[1] * width)
    best: tuple[int, int] | None = None
    start: int | None = None
    for x in range(lo, hi + 2):
        clear = x <= hi and _crossing(lines, x) <= allowed
        if clear and start is None:
            start = x
        elif not clear and start is not None:
            if best is None or x - start > best[1] - best[0]:
                best = (start, x)
            start = None
    if best is None or best[1] - best[0] < GUTTER_MIN_WIDTH * width:
        return None
    return (best[0] + best[1] - 1) / 2


def _band_clear(lines: list[Line], x: float, width: float) -> bool:
    allowed = _allowed_crossings(lines)
    half_band = GUTTER_MIN_WIDTH * width / 2
    return all(_crossing(lines, x + d) <= allowed for d in (-half_band, 0.0, half_band))


def _corners(lines: list[Line], split_x: float, height: float) -> bool:
    band = [l for l in lines if (l.y0 < CORNER_BAND * height or l.y1 > (1 - CORNER_BAND) * height)
            and len(l.text) <= 60]
    left = {_norm(l.text) for l in band if (l.x0 + l.x1) / 2 < split_x}
    right = {_norm(l.text) for l in band if (l.x0 + l.x1) / 2 >= split_x}
    return bool(left & right)


def sheet_layout(lines: list[Line], width: float, height: float) -> SheetLayout:
    landscape = width >= SPREAD_MIN_ASPECT * height
    if not landscape:
        return SheetLayout(False, None, False, False)
    gutter = _find_gutter(lines, width)
    split_x = gutter if gutter is not None else width / 2
    sides = [[l for l in lines if ((l.x0 + l.x1) / 2 >= split_x) == bool(h)] for h in (0, 1)]
    total = sum(len(l.text) for l in lines) or 1
    both = all(len(s) >= HALF_MIN_LINES and sum(len(l.text) for l in s) >= HALF_MIN_SHARE * total for s in sides)
    return SheetLayout(True, gutter, both, _corners(lines, split_x, height))


def detect_spreads(sheets: list[list[Line]], sizes: list[tuple[float, float]]) -> tuple[list[float | None], list[str]]:
    """Return, per file page, the x of the gutter to split at (``None`` = read as one page), and
    warnings for sheets whose signals disagree.

    A sheet is a confirmed spread when it is landscape, has an empty vertical band near the middle,
    has text on both sides of it, and repeats a page number or header in both corners. Once at
    least one sheet is confirmed, other sheets of the same size whose text also stays clear of that
    gutter are split too (chapter openings without headers, half-empty sheets)."""
    layouts = [sheet_layout(lines, w, h) for lines, (w, h) in zip(sheets, sizes)]
    gutters: list[float | None] = [None] * len(sheets)
    confirmed = [i for i, s in enumerate(layouts) if s.landscape and s.gutter is not None and s.both_halves
                 and s.corners]
    for i in confirmed:
        gutters[i] = layouts[i].gutter
    if confirmed:
        ref_g = statistics.median(layouts[i].gutter for i in confirmed)
        ref_w = statistics.median(sizes[i][0] for i in confirmed)
        ref_h = statistics.median(sizes[i][1] for i in confirmed)
        for i, s in enumerate(layouts):
            w, h = sizes[i]
            if (gutters[i] is None and s.landscape and sheets[i] and abs(w - ref_w) <= SAME_SIZE_TOL * ref_w
                    and abs(h - ref_h) <= SAME_SIZE_TOL * ref_h and _band_clear(sheets[i], ref_g, w)):
                gutters[i] = ref_g
    uncertain = [i + 1 for i, s in enumerate(layouts) if gutters[i] is None and s.landscape
                 and ((s.gutter is not None and s.both_halves) or (s.corners and s.gutter is None))]
    warnings = []
    if uncertain:
        warnings.append("spread_uncertain: file pages " + ", ".join(map(str, uncertain))
                        + " look partly like two pages side by side, but the signals disagree;"
                          " they were read as single pages")
    return gutters, warnings


def split_sheet(lines: list[Line], gutter: float) -> tuple[list[Line], list[Line]]:
    """Left and right halves of a spread, each in reading order; right-half lines get ``half=1``."""
    left = [l for l in lines if (l.x0 + l.x1) / 2 < gutter]
    right = [replace(l, half=1) for l in lines if (l.x0 + l.x1) / 2 >= gutter]
    key = lambda l: (round(l.y0, 1), l.x0)  # noqa: E731
    return sorted(left, key=key), sorted(right, key=key)


# --- running headers/footers and page numbers ----------------------------------------------------

def _norm(text: str) -> str:
    t = _DIGITS_RE.sub("#", text.strip().lower())
    t = _ROMAN_TOKEN_RE.sub("#", t)
    return re.sub(r"\s+", " ", t)


def _in_band(line: Line, height: float) -> bool:
    return line.y0 < BAND * height or line.y1 > (1 - BAND) * height


def _column(lines: list[Line]) -> tuple[float, float] | None:
    full = [l for l in lines if len(l.text) >= 20]
    if len(full) < 3:
        return None
    return statistics.median(l.x0 for l in full), statistics.median(l.x1 for l in full)


def classify_running(pages: list[list[Line]], heights: list[float],
                     sheet_of: list[int] | None = None) -> tuple[list[list[Line]], list[dict[str, Any]]]:
    """Remove running headers/footers, page numbers, margin numbers and punctuation specks.

    ``pages`` are logical pages (halves of a spread count separately); ``sheet_of`` maps each to
    its file page. A header counts as repeating by the number of *sheets* in the window that show
    it, so the two copies on one spread count once."""
    n = len(pages)
    sheet_of = sheet_of if sheet_of is not None else list(range(n))
    sheet_ids = sorted(set(sheet_of))
    pos = {s: k for k, s in enumerate(sheet_ids)}
    m = len(sheet_ids)
    sheet_norms: list[set[str]] = [set() for _ in range(m)]
    for i, p in enumerate(pages):
        sheet_norms[pos[sheet_of[i]]] |= {_norm(l.text) for l in p if _in_band(l, heights[i])}
    kept: list[list[Line]] = []
    removed: list[dict[str, Any]] = []
    for i, p in enumerate(pages):
        k = pos[sheet_of[i]]
        lo, hi = max(0, k - WINDOW // 2), min(m, k + WINDOW // 2)
        if hi - lo < WINDOW:
            lo, hi = max(0, min(lo, m - WINDOW)), min(m, max(hi, WINDOW))
        window = range(lo, hi)
        column = _column(p)
        out = []
        for l in p:
            reason = None
            text = l.text.strip()
            if _in_band(l, heights[i]):
                if _LONE_NUMBER_RE.match(text):
                    reason = "page_number"
                else:
                    norm = _norm(l.text)
                    count = sum(1 for j in window if norm in sheet_norms[j])
                    if count >= 2 and count >= REPEAT_SHARE * len(window):
                        reason = "running_header_footer"
            if reason is None and column and _MARGIN_PAGINATION_RE.match(text) and (l.x0 > column[1] + 2
                                                                              or l.x1 < column[0] - 2):
                reason = "margin_number"   # e.g. the original edition's page numbers in the margin
            if reason is None and _NOISE_RE.match(text.replace(" ", "")):
                reason = "ocr_noise"
            if reason:
                removed.append({"page_index": l.page, "bbox": [round(l.x0, 1), round(l.y0, 1), round(l.x1, 1),
                                                               round(l.y1, 1)], "text": l.text, "reason": reason})
            else:
                out.append(l)
        kept.append(out)
    return kept, removed


# --- footnotes ---------------------------------------------------------------------------------

def starts_note(text: str) -> bool:
    t = text.strip()
    return bool(_NOTE_MARKER_RE.match(t) or _OCR_MARKER_RE.match(t))


def _note_region(lines: list[Line], height: float, body_size: float) -> int | None:
    """Start index of the trailing block of small type that holds the notes, when there is no
    rule (OCR scans). Lines with damaged markers often get a body-like size; they count as small
    when both neighbours are small. The block must start below the top quarter of the page (it may
    end high on a short page) and contain a marker."""
    small = [l.size <= body_size - 0.8 for l in lines]
    n = len(lines)
    k = n
    while k > 0:
        i = k - 1
        sandwiched = 0 < i < n - 1 and small[i - 1] and small[i + 1]
        if not (small[i] or sandwiched):
            break
        k -= 1
    region = lines[k:]
    if not region or region[0].y0 < 0.25 * height:
        return None
    if not any(starts_note(l.text) for l in region):
        return None
    return k


def _group_notes(note_lines: list[Line], body_size: float, ocr: bool) -> list[list[Line]]:
    """One note per marker. In OCR notes a note starts at an indented line with a marker (a digit
    or an OCR look-alike); when the notes are not indented, any standard marker starts one."""
    notes: list[list[Line]] = []
    if not note_lines:
        return notes
    region_left = min(l.x0 for l in note_lines)
    indented = [l.x0 >= region_left + 0.4 * body_size for l in note_lines]
    uses_indent = ocr and any(indented)
    for l, ind in zip(note_lines, indented):
        t = l.text.strip()
        if uses_indent:
            new = ind and bool(_OCR_MARKER_RE.match(t) or _NOTE_MARKER_RE.match(t))
        else:
            new = bool(_NOTE_MARKER_RE.match(t))
        if not notes or new:
            notes.append([l])
        else:
            notes[-1].append(l)
    return notes


def split_footnotes(lines: list[Line], rules: list[float], height: float,
                    body_size: float) -> tuple[list[Line], list[list[Line]]]:
    """Lines below a horizontal rule in the lower half become footnotes. Without a rule, the
    trailing block of small type at the bottom that contains a note marker does (``_note_region``).
    Notes are grouped one per marker; a first group without a marker continues a note from the
    previous page (see ``starts_note``)."""
    rule_y = min((y for y in rules if y > height * 0.5), default=None)
    if rule_y is not None:
        body, note_lines = [], []
        for l in lines:
            if l.y0 >= rule_y - 1 or (note_lines and l.size <= body_size - 1.5 and l.y0 > note_lines[-1].y0):
                note_lines.append(l)
            else:
                body.append(l)
        return body, _group_notes(note_lines, body_size, ocr=False)
    k = _note_region(lines, height, body_size)
    if k is None:
        return list(lines), []
    return lines[:k], _group_notes(lines[k:], body_size, ocr=True)


# --- line joining and hyphenation -------------------------------------------------------------

def join_lines(lines: list[Line], document_text: str) -> tuple[str, list[dict[str, Any]], list[dict[str, int]]]:
    """Join a block's lines. A line-final ``-`` after letters followed by a lowercase start is
    joined, unless the hyphenated form occurs elsewhere in the document (then the hyphen is kept).
    Returns text, hyphenation decisions, and page-break offsets.

    Lines arrive in reading order, so consecutive lines are only ever on the same half, or at the
    continuation point from the end of one logical page to the start of the next."""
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


def _same_row(l: Line, last: Line, body_size: float) -> bool:
    """``l`` continues ``last`` on the same printed line (OCR sometimes cuts a line into words)."""
    return ((l.page, l.half) == (last.page, last.half) and abs(l.y0 - last.y0) < 0.4 * body_size
            and l.x0 >= last.x1 - 1)


def _size_change(l: Line, cur: RawBlock, nxt: Line | None) -> bool:
    """A change of type size against the block's usual size. A change under 1.5 pt only counts when
    the next line keeps the new size: OCR gives single lines sizes that are off by up to ~1 pt."""
    usual = statistics.median(x.size for x in cur.lines)
    diff = abs(l.size - usual)
    if diff >= 1.5:
        return True
    return diff > 0.6 and nxt is not None and abs(nxt.size - l.size) <= 0.6 and abs(nxt.size - usual) > 0.6


def build_blocks(pages: list[list[Line]], *, body_size: float, left: float | list[float],
                 document_text: str = "") -> list[RawBlock]:
    """Group lines into blocks. ``pages`` are logical pages in reading order (each half of a spread
    is one); ``left`` is the body margin, one value or one per logical page."""
    gap = _median_gap(pages, body_size)
    lefts = left if isinstance(left, list) else [left] * len(pages)
    blocks: list[RawBlock] = []
    cur: RawBlock | None = None
    for p, page_left in zip(pages, lefts):
        indent_min = page_left + 0.6 * body_size
        first_on_page = True
        for idx, l in enumerate(p):
            if cur is not None and not first_on_page and _same_row(l, cur.lines[-1], body_size):
                cur.lines.append(l)
                continue
            kind = "heading" if is_heading_line(l, body_size) else "paragraph"
            new = cur is None or kind != cur.kind
            if not new:
                last = cur.lines[-1]
                if kind == "heading":
                    new = abs(l.size - last.size) > 0.5 or (l.page, l.half) != (last.page, last.half)
                elif first_on_page:
                    new = l.x0 > indent_min  # a page break continues the paragraph unless indented
                else:
                    nxt = p[idx + 1] if idx + 1 < len(p) else None
                    new = (l.x0 > indent_min or _size_change(l, cur, nxt)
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


def _mode_start(lines: list[Line]) -> float | None:
    starts: dict[int, int] = {}
    for l in lines:
        starts[round(l.x0)] = starts.get(round(l.x0), 0) + 1
    return float(min(starts, key=lambda x: (-starts[x], x))) if starts else None


def body_metrics(pages: list[list[Line]]) -> tuple[float, float]:
    """Body font size (weighted by characters) and left margin (most common line start)."""
    sizes: dict[float, int] = {}
    for p in pages:
        for l in p:
            sizes[round(l.size, 1)] = sizes.get(round(l.size, 1), 0) + len(l.text)
    body = max(sizes, key=sizes.get) if sizes else 10.0
    left = _mode_start([l for p in pages for l in p])
    return body, left if left is not None else 0.0


def page_lefts(pages: list[list[Line]], body_size: float) -> list[float]:
    """Left margin per logical page. The document margin is computed per half (a spread's right
    page starts far to the right); a page uses its own most common line start when that is not
    further right than the document margin plus an indent (a scan can shift a page left, but a
    page whose lines are mostly indented must not move the margin to the indent)."""
    doc_left: dict[int, float] = {}
    for h in {l.half for p in pages for l in p}:
        doc_left[h] = _mode_start([l for p in pages for l in p if l.half == h]) or 0.0
    out = []
    for p in pages:
        if not p:
            out.append(doc_left.get(0, 0.0))
            continue
        base = doc_left[p[0].half]
        own = _mode_start(p) if len(p) >= 8 else None
        out.append(own if own is not None and own <= base + 0.6 * body_size else base)
    return out
