"""PDF extraction with PyMuPDF: spans -> lines -> blocks (research R3, R3a).

Block text is final once emitted (it becomes the immutable ``Block.text``). Per-line page
positions are kept as page-break offsets for page locators (US6).

A sheet that holds two book pages side by side (a scanned spread) is read as two logical pages,
left half then right half. ``page_index`` everywhere stays the file page index.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import pymupdf

from philreader.db.connection import new_id
from philreader.ingest.cleanup import (Line, body_metrics, build_blocks, classify_running, detect_spreads, join_lines,
                                       page_lefts, split_footnotes, split_sheet, starts_note)

EXTRACTOR_VERSION = "philreader-extract 1.4.0"
MIN_CHARS_PER_PAGE = 20
_SPACES_RE = re.compile("[  -   　]")
NO_TEXT_SHARE = 0.80
_ALL = (float("-inf"), float("inf"))


class NoTextLayer(Exception):
    message = "This PDF has no extractable text (it may be a scan). Nothing was imported."


class NotAPdf(Exception):
    message = "The file could not be opened as a PDF."


@dataclass
class Extraction:
    blocks: list[dict[str, Any]]
    pages: list[dict[str, Any]]
    toc: list[dict[str, Any]]
    removed_elements: list[dict[str, Any]]
    hyphenation_joins: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)
    title: str = ""
    extractor_version: str = EXTRACTOR_VERSION
    footnote_markers: list[dict[str, Any]] = field(default_factory=list)


def open_pdf(data: bytes) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - any parse failure means "not a usable PDF"
        raise NotAPdf() from exc
    if doc.page_count == 0:
        raise NotAPdf()
    return doc


def _clean_text(text: str) -> str:
    """Unicode space separators (e.g. U+00A0 from a font's space glyph) become plain spaces; whitespace only,
    never words. A visible U+00AD (soft hyphen) glyph is a hyphen; NFC maps e.g. U+037E to ";"."""
    return unicodedata.normalize("NFC", _SPACES_RE.sub(" ", text).replace("\u00ad", "-")).strip()


def _is_italic(span: dict[str, Any]) -> bool:
    return bool(span["flags"] & 2) or "Italic" in span["font"] or "Oblique" in span["font"]


def _italic_runs(spans: list[dict[str, Any]]) -> tuple[tuple[str, ...], bool, bool]:
    """The line's italic runs, and whether the line starts and ends inside one. Blank spans do not break a run."""
    runs: list[list[Any]] = []          # [italic, text]
    for s in spans:
        italic = _is_italic(s)
        if runs and (runs[-1][0] == italic or not s["text"].strip()):
            runs[-1][1] += s["text"]
        elif s["text"].strip():
            runs.append([italic, s["text"]])
    if not runs:
        return (), False, False
    return tuple(_clean_text(t) for i, t in runs if i), runs[0][0], runs[-1][0]


_EDGES = " .,;:!?()[]{}\"'\u2018\u2019\u201c\u201d\u2014\u2013-*\u2020\u2021"


def italic_phrases(lines: list[Line], text: str) -> list[str]:
    """The italic phrases of a block as they read in its final text: a run broken across lines is joined, and a
    footnote marker taken out of the text is taken off the phrase."""
    runs: list[list[str]] = []          # one list of pieces per phrase
    open_run = False
    for line in lines:
        for n, piece in enumerate(line.italics):
            if n == 0 and open_run and line.italic_start:
                runs[-1].append(piece)
            else:
                runs.append([piece])
        open_run = line.italic_end
    out: list[str] = []
    for pieces in runs:
        joined = [pieces[0]]
        for piece in pieces[1:]:
            forms = []
            for head in joined:
                if head.endswith("-"):
                    forms += [head[:-1] + piece, head + piece]
                else:
                    forms.append(f"{head} {piece}")
            joined = forms
        for form in joined:
            phrase = form.strip(_EDGES)
            if phrase not in text:
                phrase = re.sub(r"[\d*\u2020\u2021]+$", "", phrase).strip(_EDGES)
            if phrase and phrase in text:
                if phrase not in out:
                    out.append(phrase)
                break
    return out


def _page_lines(page: pymupdf.Page) -> list[Line]:
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s["text"]]
            text = _clean_text("".join(s["text"] for s in spans))
            if not text:
                continue
            weight: dict[float, int] = {}
            for s in spans:
                weight[round(s["size"], 1)] = weight.get(round(s["size"], 1), 0) + len(s["text"])
            size = max(weight, key=weight.get)
            bold = sum(len(s["text"]) for s in spans if s["flags"] & 16 or "Bold" in s["font"]) > len(text) / 2
            x0, y0, x1, y1 = line["bbox"]
            italics, italic_start, italic_end = _italic_runs(spans)
            out.append(Line(page=page.number, text=text, x0=x0, y0=y0, x1=x1, y1=y1, size=size, bold=bold,
                            italics=italics, italic_start=italic_start, italic_end=italic_end))
    out.sort(key=lambda l: (round(l.y0, 1), l.x0))
    return out


def _rules(page: pymupdf.Page, x_lo: float = _ALL[0], x_hi: float = _ALL[1]) -> list[float]:
    """y of horizontal rules whose midpoint lies in ``[x_lo, x_hi)`` (one half of a spread)."""
    ys = []
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] == "l":
                a, b = item[1], item[2]
                if abs(a.y - b.y) < 1.5 and abs(a.x - b.x) > 30 and x_lo <= (a.x + b.x) / 2 < x_hi:
                    ys.append((a.y + b.y) / 2)
            elif item[0] == "re":
                r = item[1]
                if r.height < 2 and r.width > 30 and x_lo <= (r.x0 + r.x1) / 2 < x_hi:
                    ys.append((r.y0 + r.y1) / 2)
    return ys


def _toc(doc: pymupdf.Document) -> list[dict[str, Any]]:
    out = []
    for entry in doc.get_toc(simple=False):
        level, title, page_no = entry[0], entry[1], entry[2]
        dest = entry[3] if len(entry) > 3 else {}
        if page_no < 1:
            continue
        y = None
        to = dest.get("to") if isinstance(dest, dict) else None
        if to is not None:
            y = float(to.y)
        out.append({"level": level, "title": title.strip(), "page_index": page_no - 1, "y": y})
    return out


def extract(data: bytes) -> Extraction:
    doc = open_pdf(data)
    sheets = [_page_lines(p) for p in doc]
    chars = [sum(len(l.text) for l in lines) for lines in sheets]
    if sum(1 for c in chars if c < MIN_CHARS_PER_PAGE) > NO_TEXT_SHARE * len(chars):
        raise NoTextLayer()

    heights = [p.rect.height for p in doc]
    gutters, warnings = detect_spreads(sheets, [(p.rect.width, p.rect.height) for p in doc])

    # Logical pages in reading order: a spread gives its left half, then its right half. Lines keep
    # the file page index; ``Line.half`` tells the halves apart.
    logical: list[list[Line]] = []
    lp_sheet: list[int] = []
    lp_xrange: list[tuple[float, float]] = []
    for i, lines in enumerate(sheets):
        g = gutters[i]
        if g is None:
            logical.append(lines)
            lp_sheet.append(i)
            lp_xrange.append(_ALL)
        else:
            left_half, right_half = split_sheet(lines, g)
            logical += [left_half, right_half]
            lp_sheet += [i, i]
            lp_xrange += [(_ALL[0], g), (g, _ALL[1])]
    lp_half = [0 if k == 0 or lp_sheet[k - 1] != lp_sheet[k] else 1 for k in range(len(logical))]

    kept, removed = classify_running(logical, [heights[s] for s in lp_sheet], sheet_of=lp_sheet)
    body_size, _ = body_metrics(kept)
    lefts = page_lefts(kept, body_size)
    body_pages: list[list[Line]] = []
    notes_by_page: list[list[list[Line]]] = []
    for k, lines in enumerate(kept):
        s = lp_sheet[k]
        body, notes = split_footnotes(lines, _rules(doc[s], *lp_xrange[k]), heights[s], body_size)
        # A first note without a marker continues the last note of the previous logical page.
        if notes and k > 0 and notes_by_page[k - 1] and not starts_note(notes[0][0].text):
            notes_by_page[k - 1][-1].extend(notes.pop(0))
        body_pages.append(body)
        notes_by_page.append(notes)
    document_text = " ".join(l.text for p in body_pages for l in p)
    raw_blocks = build_blocks(body_pages, body_size=body_size, left=lefts, document_text=document_text)

    # Interleave footnotes after the body block that is open at the end of their logical page.
    lp_index = {(lp_sheet[k], lp_half[k]): k for k in range(len(logical))}
    split_sheets = {i for i, g in enumerate(gutters) if g is not None}

    def lp_of(line: Line) -> int:
        return lp_index[(line.page, line.half)]

    blocks: list[dict[str, Any]] = []
    joins: list[dict[str, Any]] = []
    line_log: dict[str, list[Line]] = {}
    pending_notes: dict[int, list[list[Line]]] = {k: n for k, n in enumerate(notes_by_page) if n}

    def emit(kind: str, text: str, lines: list[Line], block_joins, page_breaks) -> None:
        bid = new_id()
        style = {"size": lines[0].size, "bold": lines[0].bold, "x0": round(lines[0].x0, 1)}
        if lines[0].page in split_sheets:
            style["half"] = lines[0].half
        blocks.append({"id": bid, "kind": kind, "text": text, "page_index": lines[0].page, "y": round(lines[0].y0, 2),
                       "page_breaks": page_breaks, "style": style})
        line_log[bid] = list(lines)
        for j in block_joins:
            joins.append({"block_id": bid, **j})

    def flush_notes(up_to: int) -> None:
        for k in sorted(p for p in list(pending_notes) if p <= up_to):
            for note in pending_notes.pop(k):
                text, nj, nb = join_lines(note, document_text)
                emit("note", text, note, nj, nb)

    for rb in raw_blocks:
        flush_notes(lp_of(rb.lines[0]) - 1)
        emit(rb.kind, rb.text, rb.lines, rb.joins, rb.page_breaks)
        flush_notes(lp_of(rb.lines[-1]) - 1)
    flush_notes(len(logical))

    from philreader.ingest.footnote_markers import separate

    sep = separate(blocks, joins)
    blocks, joins = sep.blocks, sep.joins
    attach_margin_numbers(removed, blocks, line_log)
    for b in blocks:
        b["italics"] = italic_phrases(line_log.get(b["id"], []), b["text"])

    pages = []
    for p in doc:
        try:
            label = p.get_label() or None
        except Exception:  # noqa: BLE001
            label = None
        pages.append({"file_index": p.number, "width": p.rect.width, "height": p.rect.height, "label": label})
    meta_title = (doc.metadata or {}).get("title") or ""
    return Extraction(blocks=blocks, pages=pages, toc=_toc(doc), removed_elements=removed, hyphenation_joins=joins,
                      warnings=warnings, title=meta_title.strip(), footnote_markers=sep.markers,
                      extractor_version=f"{EXTRACTOR_VERSION} / pymupdf {pymupdf.VersionBind}")


def attach_margin_numbers(removed: list[dict[str, Any]], blocks: list[dict[str, Any]], line_log: dict[str, list[Line]]) -> None:
    """Give each removed marginal page number the block and offset of the line it sits beside (US7, FR-007).

    The number stays out of the body text; it becomes a locator at that offset. The offset is found by
    locating the line's opening words in the block text, with a proportional fallback."""
    texts = {x["id"]: x["text"] for x in blocks}
    for r in removed:
        if r.get("reason") != "margin_number":
            continue
        y0, y1 = r["bbox"][1], r["bbox"][3]
        best: tuple[float, str, int] | None = None
        for bid, lines in line_log.items():
            for i, l in enumerate(lines):
                if l.page != r["page_index"]:
                    continue
                if l.y0 - 3 <= y1 and l.y1 + 3 >= y0:
                    dist = 0.0
                elif l.y1 < y0:
                    dist = y0 - l.y1 + 1000       # a line above, when none sits beside the number
                else:
                    continue
                if best is None or dist < best[0]:
                    best = (dist, bid, i)
        if best is None or best[1] not in texts:
            continue
        _, bid, idx = best
        text, lines = texts[bid], line_log[bid]
        cursor, offset = 0, 0
        for i, l in enumerate(lines[: idx + 1]):
            prefix = l.text.strip()[:20]
            at = text.find(prefix, cursor) if prefix else -1
            if at < 0:
                at = min(len(text), round(len(text) * i / max(1, len(lines))))
            offset, cursor = at, max(cursor, at)
        r["block_id"], r["offset"] = bid, offset
