"""Reading-unit boundaries: proposal (R4) and confirmation into reading units.

``create_units`` is shared by pasted text and PDFs: it turns a confirmed boundary set into
ReadingUnits, Blocks, SourceSentences, Locators and Chunks (all immutable).
"""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, sha256_nfc
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import units as units_repo
from philreader.render.profiles import Profile
from philreader.segment.chunking import ChunkingConfig, chunk_block, word_count
from philreader.segment.sentences import segment


def create_units(db: Database, profile: Profile, *, document_id: str, boundary_set_id: str,
                 boundaries: list[dict[str, Any]], xblocks: list[dict[str, Any]],
                 locator_fn=None, footnote_markers: list[dict[str, Any]] | None = None,
                 margin_numbers: list[dict[str, Any]] | None = None) -> list[str]:
    """Create one reading unit per boundary.

    ``boundaries``: ordered ``[{block_start_id, title, level}]`` referring to extracted blocks.
    ``xblocks``: the extraction's blocks in source order. Body blocks between one boundary and the
    next belong to that unit; ``note`` blocks are placed after the body blocks of the unit whose
    pages they sit on (or the unit they follow), so they are never merged into body text.
    ``locator_fn(xblock, block_text) -> [{offset, page_id, display}]`` supplies page locators.
    """
    index = {b["id"]: i for i, b in enumerate(xblocks)}
    starts = []
    for b in boundaries:
        if b["block_start_id"] not in index:
            raise ValueError(f"unknown block {b['block_start_id']}")
        starts.append(index[b["block_start_id"]])
    if not starts or starts != sorted(set(starts)):
        raise ValueError("boundaries must be distinct and in source order")
    if any(xblocks[i]["kind"] == "note" for i in starts):
        raise ValueError("a boundary cannot start at a note block")

    cfg = ChunkingConfig.from_profile(profile.chunking)
    unit_ids: list[str] = []
    # Blocks before the first boundary (title page, contents) belong to no unit; they stay in the
    # extraction record, and the reader can add a boundary to include them.
    ranges = list(zip(starts, starts[1:] + [len(xblocks)]))
    made: dict[str, str | None] = {}
    with db.tx():
        for seq, ((lo, hi), b) in enumerate(zip(ranges, boundaries)):
            body = [x for x in xblocks[lo:hi] if x["kind"] != "note"]
            notes = [x for x in xblocks[lo:hi] if x["kind"] == "note"]
            members = body + notes
            if not members:
                raise ValueError(f"reading unit {b.get('title')!r} has no text")
            unit_text_hash = sha256_nfc("\n\n".join(x["text"] for x in members))
            unit_id = units_repo.insert_unit(
                db, document_id=document_id, boundary_set_id=boundary_set_id, seq=seq,
                title=b.get("title") or f"Part {seq + 1}", level=int(b.get("level") or 1),
                text_sha256=unit_text_hash)
            unit_ids.append(unit_id)
            for block_seq, x in enumerate(members):
                made[x["id"]] = None
                made[x["id"]] = add_block(db, profile, cfg, unit_id, block_seq, x, locator_fn)
    for m in footnote_markers or []:
        if m.get("linked") and made.get(m["block_id"]):
            units_repo.insert_footnote_ref(db, block_id=made[m["block_id"]], offset=m["offset"], marker=m["marker"],
                                           note_block_id=made.get(m["note_block_id"]))
    if margin_numbers:
        from philreader.db.repo import documents as docs_repo

        page_ids = {p["file_index"]: p["id"] for p in docs_repo.pages_for(db, document_id)}
        for r in margin_numbers:
            block_id, page_id = made.get(r.get("block_id")), page_ids.get(r["page_index"])
            if block_id and page_id:
                units_repo.insert_margin_locator(db, block_id=block_id, offset=int(r["offset"]), page_id=page_id,
                                                 display=r["text"].strip())
    return unit_ids


def add_block(db: Database, profile: Profile, cfg: ChunkingConfig, unit_id: str, block_seq: int,
              x: dict[str, Any], locator_fn=None) -> str:
    text = x["text"]
    block_id = units_repo.insert_block(
        db, reading_unit_id=unit_id, seq=block_seq, kind=x["kind"], text=text,
        text_sha256=sha256_nfc(text), word_count=word_count(text), extracted_block_id=x.get("id"))
    spans = segment(text, profile.abbreviations) or [(0, len(text))]
    units_repo.insert_sentences(db, block_id, block_seq, spans)
    for cseq, plan in enumerate(chunk_block(text, spans, cfg)):
        start, end = spans[plan.first][0], spans[plan.last][1]
        chunks_repo.insert_chunk(db, block_id=block_id, seq=cseq, first_sentence_seq=plan.first,
                                 last_sentence_seq=plan.last, part_of_split=plan.part_of_split,
                                 text_sha256=sha256_nfc(text[start:end]))
    if locator_fn is not None:
        locs = locator_fn(x, text)
        if locs:
            units_repo.insert_locators(db, block_id, locs)
    return block_id


# --- proposals (research R4) -----------------------------------------------------------------------

import re as _re
import statistics as _st

_HEADING_RES = [_re.compile(r"^§\s*\d+"),
                _re.compile(r"^(Chapter|CHAPTER|Part|PART|Book|BOOK|Section|SECTION)\s+[\dIVXLC]+\b"),
                _re.compile(r"^[IVXLC]+\.?$")]
HEADING_THRESHOLD = 3.0


def pick_bookmark_level(toc: list[dict[str, Any]]) -> int | None:
    """The shallowest outline level with 3-60 entries whose median spacing is at least 3 pages."""
    for level in sorted({t["level"] for t in toc}):
        entries = [t for t in toc if t["level"] == level]
        if not 3 <= len(entries) <= 60:
            continue
        pages = sorted(t["page_index"] for t in entries)
        gaps = [b - a for a, b in zip(pages, pages[1:])]
        if gaps and _st.median(gaps) >= 3:
            return level
    return None


def snap(xblocks: list[dict[str, Any]], *, page_index: int, y: float | None) -> str | None:
    """The first non-note block starting at or after the position, so a boundary never splits a
    paragraph."""
    tol = 4.0
    for b in xblocks:
        if b["kind"] == "note" or b.get("page_index") is None:
            continue
        if b["page_index"] > page_index or (b["page_index"] == page_index and (y is None or b["y"] >= y - tol)):
            return b["id"]
    return None


def propose_from_bookmarks(toc: list[dict[str, Any]], xblocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    level = pick_bookmark_level(toc)
    if level is None:
        return None
    out, seen = [], set()
    for t in [t for t in toc if t["level"] == level]:
        bid = snap(xblocks, page_index=t["page_index"], y=t["y"])
        if bid and bid not in seen:
            seen.add(bid)
            out.append({"block_start_id": bid, "title": t["title"], "level": 1})
    order = {b["id"]: i for i, b in enumerate(xblocks)}
    out.sort(key=lambda b: order[b["block_start_id"]])
    return {"source": "bookmarks", "inferred": False, "boundaries": out} if out else None


def heading_score(b: dict[str, Any], body: float, spread: float) -> float:
    text = b["text"].strip()
    style = b.get("style") or {}
    score = 0.0
    if len(text) > 120 or b["kind"] == "note":
        return 0.0
    z = (style.get("size", body) - body) / spread
    if z >= 1.5:
        score += 2
    if style.get("bold"):
        score += 1
    if any(r.match(text) for r in _HEADING_RES):
        score += 2
    if b["kind"] == "heading":
        score += 1
    if b.get("y") is not None and b["y"] < 150:
        score += 0.5
    return score


def propose_from_headings(xblocks: list[dict[str, Any]]) -> dict[str, Any] | None:
    sizes = [b.get("style", {}).get("size") for b in xblocks if b["kind"] == "paragraph" and b.get("style")]
    sizes = [s for s in sizes if s]
    body = _st.median(sizes) if sizes else 10.0
    spread = max(_st.pstdev(sizes) if len(sizes) > 1 else 0.0, 0.5)
    out = []
    for b in xblocks:
        if heading_score(b, body, spread) >= HEADING_THRESHOLD:
            out.append({"block_start_id": b["id"], "title": b["text"].strip(), "level": 1})
    return {"source": "headings", "inferred": True, "boundaries": out} if out else None


def propose(toc: list[dict[str, Any]], xblocks: list[dict[str, Any]], fallback_title: str) -> dict[str, Any]:
    prop = propose_from_bookmarks(toc, xblocks) or propose_from_headings(xblocks)
    if prop is None:
        first = next(b for b in xblocks if b["kind"] != "note")
        prop = {"source": "none", "inferred": True,
                "boundaries": [{"block_start_id": first["id"], "title": fallback_title, "level": 1}]}
    return prop
