"""Repair groups: consecutive damaged blocks in one reading unit, up to about 1,500 words
(specs/002-source-repair research R6). Text only; no page images (FR-012a, Principle VI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from philreader.db.connection import Database, loads
from philreader.repair.validator import GBlock, GSentence

DEFAULT_GROUP_WORDS = 1500


@dataclass
class Group:
    index: int
    unit_id: str
    blocks: list[GBlock] = field(default_factory=list)
    block_seq: dict[str, int] = field(default_factory=dict)       # block_id -> seq in the unit
    pages: set[int] = field(default_factory=set)

    @property
    def words(self) -> int:
        return sum(len(b.text.split()) for b in self.blocks)

    def lookup(self) -> dict[str, tuple[GBlock, GSentence]]:
        return {s.label: (b, s) for b in self.blocks for s in b.sentences}


def document_blocks(db: Database, document_id: str) -> list[dict[str, Any]]:
    """Every block of the document's confirmed reading units, in reading order, with pages and fixed offsets."""
    from philreader.db.repo import documents as docs_repo
    from philreader.db.repo import units as units_repo

    bs = docs_repo.latest_boundary_set(db, document_id, status="confirmed")
    if bs is None:
        return []
    out = []
    for unit in units_repo.units_for_set(db, bs["id"]):
        sentences: dict[str, list[GSentence]] = {}
        for s in units_repo.sentences_for_unit(db, unit["id"]):
            sentences.setdefault(s["block_id"], []).append(GSentence(s["id"], s["label"], s["start"], s["end"]))
        for b in units_repo.blocks_for_unit(db, unit["id"]):
            x = db.one("SELECT page_index, page_breaks FROM extracted_blocks WHERE id = ?", (b["extracted_block_id"],)) \
                if b["extracted_block_id"] else None
            breaks = loads(x["page_breaks"], []) if x else []
            first = x["page_index"] if x and x["page_index"] is not None else 0   # pasted text counts as page 0
            pages = {first}
            pages |= {br["page_index"] for br in breaks}
            fixed = [br["offset"] for br in breaks]
            fixed += [r["offset"] for r in units_repo.footnote_refs_for_block(db, b["id"])]
            out.append({"unit_id": unit["id"], "unit_title": unit["title"], "block_id": b["id"], "seq": b["seq"],
                        "kind": b["kind"], "text": b["text"], "sentences": sentences.get(b["id"], []),
                        "first_page": first, "pages": pages, "fixed": fixed})
    return out


def build_groups(blocks: list[dict[str, Any]], pages: set[int], *, max_words: int = DEFAULT_GROUP_WORDS) -> list[Group]:
    """Group the blocks that touch any of ``pages``; a group never spans reading units or a gap."""
    groups: list[Group] = []
    current: Group | None = None
    last_seq = None
    for b in blocks:
        selected = bool(b["pages"] & pages) and b["sentences"] and b["kind"] != "heading"
        if not selected:
            current, last_seq = None, None
            continue
        gap = current is not None and (b["unit_id"] != current.unit_id or b["seq"] != last_seq + 1)
        too_big = current is not None and current.words + len(b["text"].split()) > max_words
        if current is None or gap or too_big:
            current = Group(len(groups), b["unit_id"])
            groups.append(current)
        current.blocks.append(GBlock(b["block_id"], b["text"], b["sentences"], b["first_page"], b["fixed"]))
        current.block_seq[b["block_id"]] = b["seq"]
        current.pages |= b["pages"] & pages
        last_seq = b["seq"]
    return groups
