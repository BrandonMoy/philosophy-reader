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
                 locator_fn=None) -> list[str]:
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
    ranges = list(zip(starts, starts[1:] + [len(xblocks)]))
    # Leading blocks before the first boundary belong to the first unit.
    ranges[0] = (0, ranges[0][1])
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
                add_block(db, profile, cfg, unit_id, block_seq, x, locator_fn)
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
