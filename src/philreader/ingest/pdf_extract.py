"""PDF extraction with PyMuPDF: spans -> lines -> blocks (research R3, R3a).

Block text is final once emitted (it becomes the immutable ``Block.text``). Per-line page
positions are kept as page-break offsets for page locators (US6).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import pymupdf

from philreader.db.connection import new_id
from philreader.ingest.cleanup import Line, body_metrics, build_blocks, classify_running, split_footnotes

EXTRACTOR_VERSION = "philreader-extract 1.0.0"
MIN_CHARS_PER_PAGE = 20
_SPACES_RE = re.compile("[\u00a0\u2000-\u200a\u202f\u205f\u3000]")
NO_TEXT_SHARE = 0.80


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


def open_pdf(data: bytes) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - any parse failure means "not a usable PDF"
        raise NotAPdf() from exc
    if doc.page_count == 0:
        raise NotAPdf()
    return doc


def _page_lines(page: pymupdf.Page) -> list[Line]:
    out = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s["text"]]
            # Unicode space separators (e.g. U+00A0 from a font's space glyph) become plain spaces;
            # whitespace only, never words.
            # A visible U+00AD (soft hyphen) glyph is a hyphen; NFC maps e.g. U+037E to ";".
            text = _SPACES_RE.sub(" ", "".join(s["text"] for s in spans)).replace("­", "-")
            text = unicodedata.normalize("NFC", text).strip()
            if not text:
                continue
            weight: dict[float, int] = {}
            for s in spans:
                weight[round(s["size"], 1)] = weight.get(round(s["size"], 1), 0) + len(s["text"])
            size = max(weight, key=weight.get)
            bold = sum(len(s["text"]) for s in spans if s["flags"] & 16 or "Bold" in s["font"]) > len(text) / 2
            x0, y0, x1, y1 = line["bbox"]
            out.append(Line(page=page.number, text=text, x0=x0, y0=y0, x1=x1, y1=y1, size=size, bold=bold))
    out.sort(key=lambda l: (round(l.y0, 1), l.x0))
    return out


def _rules(page: pymupdf.Page) -> list[float]:
    ys = []
    for d in page.get_drawings():
        for item in d["items"]:
            if item[0] == "l":
                a, b = item[1], item[2]
                if abs(a.y - b.y) < 1.5 and abs(a.x - b.x) > 30:
                    ys.append((a.y + b.y) / 2)
            elif item[0] == "re":
                r = item[1]
                if r.height < 2 and r.width > 30:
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
    raw_pages = [_page_lines(p) for p in doc]
    chars = [sum(len(l.text) for l in lines) for lines in raw_pages]
    if sum(1 for c in chars if c < MIN_CHARS_PER_PAGE) > NO_TEXT_SHARE * len(chars):
        raise NoTextLayer()

    heights = [p.rect.height for p in doc]
    kept, removed = classify_running(raw_pages, heights)
    body_size, left = body_metrics(kept)
    body_pages: list[list[Line]] = []
    notes_by_page: list[list[list[Line]]] = []
    for i, lines in enumerate(kept):
        body, notes = split_footnotes(lines, _rules(doc[i]), heights[i], body_size)
        body_pages.append(body)
        notes_by_page.append(notes)
    document_text = " ".join(l.text for p in body_pages for l in p)
    raw_blocks = build_blocks(body_pages, body_size=body_size, left=left, document_text=document_text)

    # Interleave footnotes after the body block that is open at the end of their page.
    from philreader.ingest.cleanup import join_lines

    blocks: list[dict[str, Any]] = []
    joins: list[dict[str, Any]] = []
    pending_notes: dict[int, list[list[Line]]] = {i: n for i, n in enumerate(notes_by_page) if n}

    def emit(kind: str, text: str, lines: list[Line], block_joins, page_breaks) -> None:
        bid = new_id()
        blocks.append({"id": bid, "kind": kind, "text": text, "page_index": lines[0].page, "y": round(lines[0].y0, 2),
                       "page_breaks": page_breaks,
                       "style": {"size": lines[0].size, "bold": lines[0].bold, "x0": round(lines[0].x0, 1)}})
        for j in block_joins:
            joins.append({"block_id": bid, **j})

    def flush_notes(up_to_page: int) -> None:
        for page in sorted(p for p in list(pending_notes) if p <= up_to_page):
            for note in pending_notes.pop(page):
                text, nj, nb = join_lines(note, document_text)
                emit("note", text, note, nj, nb)

    for rb in raw_blocks:
        flush_notes(rb.page_index - 1)
        emit(rb.kind, rb.text, rb.lines, rb.joins, rb.page_breaks)
        flush_notes(rb.lines[-1].page - 1)
    flush_notes(len(doc))

    pages = []
    for p in doc:
        try:
            label = p.get_label() or None
        except Exception:  # noqa: BLE001
            label = None
        pages.append({"file_index": p.number, "width": p.rect.width, "height": p.rect.height, "label": label})
    meta_title = (doc.metadata or {}).get("title") or ""
    return Extraction(blocks=blocks, pages=pages, toc=_toc(doc), removed_elements=removed, hyphenation_joins=joins,
                      title=meta_title.strip(),
                      extractor_version=f"{EXTRACTOR_VERSION} / pymupdf {pymupdf.VersionBind}")
