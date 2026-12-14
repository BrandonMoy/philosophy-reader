"""PDF import (US3): retain the original, extract, record pages, and propose boundaries.

Nothing is written when the PDF has no text layer (US3-5). Rendering waits until the reader
confirms the boundaries, which creates a ``user`` BoundarySet and the reading units (FR-003).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from philreader.config import long_path
from philreader.db.connection import Database, loads, sha256_bytes
from philreader.db.repo import documents as docs_repo
from philreader.ingest import pdf_extract
from philreader.ingest.boundaries import create_units, propose
from philreader.render.profiles import Profile


@dataclass
class PdfImportResult:
    document_id: str
    existing: bool = False


def import_pdf(db: Database, profile: Profile, *, originals_dir: Path, data: bytes, filename: str) -> PdfImportResult:
    sha = sha256_bytes(data)
    existing = docs_repo.find_by_sha(db, sha)
    if existing is not None:
        return PdfImportResult(existing["id"], existing=True)
    ex = pdf_extract.extract(data)  # raises NoTextLayer / NotAPdf before anything is written
    from philreader.ingest.pagelabels import assign_labels

    numbering, labels, label_warnings = assign_labels(ex.pages, ex.removed_elements)
    warnings = [*ex.warnings, *label_warnings]
    title = ex.title or Path(filename).stem or "Untitled PDF"
    proposal = propose(ex.toc, ex.blocks, title)
    if proposal["inferred"] and proposal["source"] == "headings":
        warnings.append("inferred_boundaries")
    original = long_path(Path(originals_dir) / f"{sha}.pdf")
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_bytes(data)
    with db.tx():
        doc_id = docs_repo.insert_document(db, title=title, kind="pdf", original_sha256=sha,
                                           original_path=f"originals/{sha}.pdf", page_numbering=numbering,
                                           profile_id=profile.id)
        ext_id = docs_repo.insert_extraction(db, document_id=doc_id, extractor_version=ex.extractor_version,
                                             removed_elements=ex.removed_elements,
                                             hyphenation_joins=ex.hyphenation_joins, warnings=warnings,
                                             footnote_markers=ex.footnote_markers)
        docs_repo.insert_extracted_blocks(db, ext_id, ex.blocks)
        docs_repo.insert_pages(db, doc_id, [{**p, "printed_label": labels[p["file_index"]]} for p in ex.pages])
        docs_repo.insert_boundary_set(db, document_id=doc_id, source=proposal["source"], status="proposed",
                                      boundaries=proposal["boundaries"], inferred=proposal["inferred"])
        from philreader.ingest.quality import ensure_quality_report

        ensure_quality_report(db, doc_id)   # local scoring, no model call (FR-001)
    return PdfImportResult(doc_id)


class OriginalMissing(Exception):
    """The retained original PDF is gone or no longer matches its recorded hash."""


@dataclass
class ReextractResult:
    changed: bool
    extractor_version: str
    previous_version: str | None
    carried_forward: int = 0  # confirmed boundaries mapped onto the new blocks


def _block_signature(blocks: list[dict[str, Any]]) -> list[tuple]:
    return [(b.get("kind", "paragraph"), b["text"], b.get("page_index"), tuple(b.get("italics") or ()))
            for b in blocks]


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def carry_forward(boundaries: list[dict[str, Any]], old_blocks: dict[str, dict[str, Any]],
                  new_blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map confirmed boundaries (old block ids) onto a new extraction's blocks.

    Each boundary moves to the block on the same PDF page whose text starts like the old start
    block's text; failing that, the block nearest the old block's position on that page; failing
    that, the first block on a later page. Boundaries that land on a block already taken are dropped.
    """
    body = [b for b in new_blocks if b["kind"] != "note"]
    out, taken = [], set()
    for bd in boundaries:
        old = old_blocks.get(bd["block_start_id"])
        if old is None:
            continue
        same_page = [b for b in body if b["page_index"] == old["page_index"]]
        key = _norm(old["text"])[:60]
        pick = next((b for b in same_page if key and _norm(b["text"]).startswith(key)), None)
        if pick is None and key:
            short = key[:20]
            pick = next((b for b in same_page if _norm(b["text"]).startswith(short)), None)
        if pick is None and same_page:
            pick = min(same_page, key=lambda b: abs((b["y"] or 0) - (old["y"] or 0)))
        if pick is None:
            pick = next((b for b in body if (b["page_index"] or 0) > (old["page_index"] or 0)), None)
        if pick is None or pick["id"] in taken:
            continue
        taken.add(pick["id"])
        out.append({"block_start_id": pick["id"], "title": bd.get("title") or "Untitled",
                    "level": int(bd.get("level") or 1)})
    order = {b["id"]: i for i, b in enumerate(new_blocks)}
    out.sort(key=lambda b: order[b["block_start_id"]])
    return out


def reextract_pdf(db: Database, *, data_dir: Path, document_id: str) -> ReextractResult:
    """Run the current extractor over the retained original (Principle IV: append, never replace).

    A new extraction record and a new proposed boundary set are added; earlier extractions,
    reading units and renderings stay. When boundaries were already confirmed they are carried
    forward onto the new blocks so the reader only has to check and re-confirm them. Pages are
    immutable and keyed by file index, so page rows and printed labels are kept as they are.
    Nothing is written when the new extraction is identical to the latest one.
    """
    doc = docs_repo.get_document(db, document_id)
    if doc is None or doc["kind"] != "pdf":
        raise ValueError("Only PDF documents can be re-extracted.")
    path = long_path(Path(data_dir) / Path(doc["original_path"]))
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise OriginalMissing("The original PDF is missing from the data folder.") from exc
    if sha256_bytes(data) != doc["original_sha256"]:
        raise OriginalMissing("The stored original PDF no longer matches the file that was imported.")
    ex = pdf_extract.extract(data)
    old_pages = docs_repo.pages_for(db, document_id)
    if len(ex.pages) != len(old_pages):
        raise ValueError("The new extraction has a different number of pages; it cannot replace the old one.")

    prev = docs_repo.latest_extraction(db, document_id)
    prev_blocks = docs_repo.extracted_blocks(db, prev["id"]) if prev else []
    if prev is not None and _block_signature(prev_blocks) == _block_signature(ex.blocks):
        return ReextractResult(False, ex.extractor_version, prev["extractor_version"])

    warnings = list(ex.warnings)
    if doc["page_numbering"] == "file_index":
        warnings.append("page_numbering_fallback")
    # Extracted blocks already carry their ids (as in import_pdf), so the proposal is built first.
    confirmed = docs_repo.latest_boundary_set(db, document_id, status="confirmed")
    carried: list[dict[str, Any]] = []
    if confirmed is not None:
        carried = carry_forward(loads(confirmed["boundaries"]), {b["id"]: b for b in prev_blocks}, ex.blocks)
    if carried:
        proposal = {"source": "user", "boundaries": carried, "inferred": False}
    else:
        proposal = propose(ex.toc, ex.blocks, doc["title"])
        if proposal["inferred"] and proposal["source"] == "headings":
            warnings.append("inferred_boundaries")
    with db.tx():
        ext_id = docs_repo.insert_extraction(db, document_id=document_id, extractor_version=ex.extractor_version,
                                             removed_elements=ex.removed_elements,
                                             hyphenation_joins=ex.hyphenation_joins, warnings=warnings,
                                             footnote_markers=ex.footnote_markers)
        docs_repo.insert_extracted_blocks(db, ext_id, ex.blocks)
        docs_repo.insert_boundary_set(db, document_id=document_id, source=proposal["source"], status="proposed",
                                      boundaries=proposal["boundaries"], inferred=proposal["inferred"])
        from philreader.ingest.quality import ensure_quality_report

        ensure_quality_report(db, document_id)   # the new extraction gets its own report
    return ReextractResult(True, ex.extractor_version, prev["extractor_version"] if prev else None, len(carried))


def confirmed_is_stale(db: Database, document_id: str, confirmed) -> bool:
    """True when the confirmed boundaries refer to an extraction older than the latest one."""
    if confirmed is None:
        return False
    bounds = loads(confirmed["boundaries"], [])
    ext = docs_repo.latest_extraction(db, document_id)
    if not bounds or ext is None:
        return False
    row = db.one("SELECT 1 FROM extracted_blocks WHERE id = ? AND extraction_id = ?",
                 (bounds[0]["block_start_id"], ext["id"]))
    return row is None


def document_blocks(db: Database, document_id: str) -> list[dict[str, Any]]:
    ext = docs_repo.latest_extraction(db, document_id)
    return docs_repo.extracted_blocks(db, ext["id"]) if ext else []


def confirm_boundaries(db: Database, profile: Profile, document_id: str,
                       boundaries: list[dict[str, Any]]) -> list[str]:
    from philreader.ingest.locators import locator_builder

    xblocks = document_blocks(db, document_id)
    ids = {b["id"] for b in xblocks}
    clean = []
    for b in boundaries:
        if b.get("block_start_id") not in ids:
            raise ValueError(f"Unknown block {b.get('block_start_id')!r}.")
        clean.append({"block_start_id": b["block_start_id"], "title": (b.get("title") or "").strip() or "Untitled",
                      "level": int(b.get("level") or 1)})
    if not clean:
        raise ValueError("At least one boundary is required.")
    order = {b["id"]: i for i, b in enumerate(xblocks)}
    clean.sort(key=lambda b: order[b["block_start_id"]])
    with db.tx():
        bs_id = docs_repo.insert_boundary_set(db, document_id=document_id, source="user", status="confirmed",
                                              boundaries=clean)
        return create_units(db, profile, document_id=document_id, boundary_set_id=bs_id, boundaries=clean,
                            xblocks=xblocks, locator_fn=locator_builder(db, document_id),
                            footnote_markers=loads(docs_repo.latest_extraction(db, document_id)["footnote_markers"], []),
                            margin_numbers=[r for r in loads(docs_repo.latest_extraction(db, document_id)["removed_elements"], [])
                                            if r.get("reason") == "margin_number" and r.get("block_id")])
