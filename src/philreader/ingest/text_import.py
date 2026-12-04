"""Pasted text -> Document, ExtractionRecord, BoundarySet, ReadingUnits, Blocks, Sentences, Chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass

from philreader.db.connection import Database, nfc, sha256_nfc
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import units as units_repo
from philreader.ingest.boundaries import create_units
from philreader.render.profiles import Profile

EXTRACTOR_VERSION = "philreader-text 1.0.0"
_BLANK_LINE_RE = re.compile(r"\n[ \t\r\f\v]*\n")


@dataclass
class ImportResult:
    document_id: str
    reading_unit_ids: list[str]
    existing: bool = False


def split_paragraphs(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return [p.strip() for p in _BLANK_LINE_RE.split(text) if p.strip()]


def import_text(db: Database, profile: Profile, *, title: str, text: str,
                boundaries: list[int] | None = None) -> ImportResult:
    sha = sha256_nfc(text)
    existing = docs_repo.find_by_sha(db, sha)
    if existing is not None:
        return ImportResult(existing["id"], _unit_ids(db, existing["id"]), existing=True)

    paragraphs = [nfc(p) for p in split_paragraphs(text)]
    if not paragraphs:
        raise ValueError("The pasted text is empty.")
    starts = boundaries if boundaries is not None else [0]
    if (not starts or starts[0] != 0 or starts != sorted(set(starts))
            or any(i < 0 or i >= len(paragraphs) for i in starts)):
        raise ValueError("Boundaries must start at 0, be increasing, and refer to existing paragraphs.")
    title = (title or "").strip() or paragraphs[0][:80]

    with db.tx():
        doc_id = docs_repo.insert_document(db, title=title, kind="text", original_sha256=sha, original_path=None,
                                           page_numbering="none", profile_id=profile.id)
        ext_id = docs_repo.insert_extraction(db, document_id=doc_id, extractor_version=EXTRACTOR_VERSION,
                                             raw_text=text)
        xids = docs_repo.insert_extracted_blocks(db, ext_id, [{"kind": "paragraph", "text": p} for p in paragraphs])
        xblocks = docs_repo.extracted_blocks(db, ext_id)
        bounds = [{"block_start_id": xids[i], "title": title if n == 0 else _unit_title(paragraphs[i], n),
                   "level": 1} for n, i in enumerate(starts)]
        if len(bounds) > 1:
            bounds[0]["title"] = f"{title} (1)"
        bs_id = docs_repo.insert_boundary_set(db, document_id=doc_id, source="paste", status="confirmed",
                                              boundaries=bounds)
        unit_ids = create_units(db, profile, document_id=doc_id, boundary_set_id=bs_id, boundaries=bounds,
                                xblocks=xblocks)
    return ImportResult(doc_id, unit_ids)


def _unit_title(first_paragraph: str, n: int) -> str:
    line = first_paragraph.splitlines()[0]
    return line if len(line) <= 80 else f"Part {n + 1}"


def _unit_ids(db: Database, document_id: str) -> list[str]:
    bs = docs_repo.latest_boundary_set(db, document_id, status="confirmed")
    if bs is None:
        return []
    return [u["id"] for u in units_repo.units_for_set(db, bs["id"])]
