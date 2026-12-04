"""PDF import (US3): retain the original, extract, record pages, and propose boundaries.

Nothing is written when the PDF has no text layer (US3-5). Rendering waits until the reader
confirms the boundaries, which creates a ``user`` BoundarySet and the reading units (FR-003).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from philreader.config import long_path
from philreader.db.connection import Database, sha256_bytes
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
                                             hyphenation_joins=ex.hyphenation_joins, warnings=warnings)
        docs_repo.insert_extracted_blocks(db, ext_id, ex.blocks)
        docs_repo.insert_pages(db, doc_id, [{**p, "printed_label": labels[p["file_index"]]} for p in ex.pages])
        docs_repo.insert_boundary_set(db, document_id=doc_id, source=proposal["source"], status="proposed",
                                      boundaries=proposal["boundaries"], inferred=proposal["inferred"])
    return PdfImportResult(doc_id)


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
                            xblocks=xblocks, locator_fn=locator_builder(db, document_id))
