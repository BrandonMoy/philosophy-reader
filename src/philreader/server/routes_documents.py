"""Documents, import, and library endpoints."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from philreader.config import long_path
from philreader.db.connection import loads
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import units as units_repo
from philreader.ingest.text_import import import_text
from philreader.server.app import ApiError, AppState, get_state

router = APIRouter(prefix="/api")


class TextImport(BaseModel):
    title: str = Field(default="", max_length=300)
    text: str = Field(min_length=1, max_length=5_000_000)
    boundaries: list[int] | None = None


def document_dict(row) -> dict[str, Any]:
    return {k: row[k] for k in ("id", "title", "kind", "original_sha256", "page_numbering", "imported_at",
                                 "profile_id")}


def unit_summaries(state: AppState, document_id: str) -> list[dict[str, Any]]:
    bs = docs_repo.latest_boundary_set(state.db, document_id, status="confirmed")
    if bs is None:
        return []
    out = []
    for u in units_repo.units_for_set(state.db, bs["id"]):
        row = state.db.one(
            """SELECT COUNT(*) AS total, SUM(c.status = 'ready') AS ready FROM chunks c
               JOIN blocks b ON b.id = c.block_id WHERE b.reading_unit_id = ?""", (u["id"],))
        out.append({"id": u["id"], "title": u["title"], "seq": u["seq"], "parent_id": u["parent_id"],
                    "level": u["level"], "chunks_total": row["total"] or 0, "chunks_ready": row["ready"] or 0})
    return out


@router.post("/documents/text", status_code=201)
def post_text(body: TextImport, state: AppState = Depends(get_state)):
    try:
        res = import_text(state.db, state.profile(), title=body.title, text=body.text, boundaries=body.boundaries)
    except ValueError as exc:
        raise ApiError(422, "invalid_text", str(exc)) from exc
    doc = docs_repo.get_document(state.db, res.document_id)
    return {"document": document_dict(doc), "reading_unit_id": res.reading_unit_ids[0] if res.reading_unit_ids else None,
            "reading_unit_ids": res.reading_unit_ids, "existing": res.existing}


def boundary_status(state: AppState, document_id: str, units: list) -> str:
    """'confirmed' once units exist, unless a re-extraction has superseded the confirmed boundaries."""
    if not units:
        return "proposed"
    confirmed = docs_repo.latest_boundary_set(state.db, document_id, status="confirmed")
    return "proposed" if confirmed_is_stale(state.db, document_id, confirmed) else "confirmed"


def _quality_verdict(state: AppState, document_id: str) -> str | None:
    from philreader.ingest.quality import ensure_quality_report

    report = ensure_quality_report(state.db, document_id)
    return report["verdict"] if report else None


@router.get("/documents")
def list_documents(state: AppState = Depends(get_state)):
    out = []
    for d in docs_repo.list_documents(state.db):
        units = unit_summaries(state, d["id"])
        ext = docs_repo.latest_extraction(state.db, d["id"])
        out.append({**document_dict(d),
                    "units_rendered": sum(1 for u in units if u["chunks_total"] and u["chunks_ready"] == u["chunks_total"]),
                    "units_total": len(units), "units": units,
                    "extractor_version": ext["extractor_version"] if ext else None,
                    "quality": _quality_verdict(state, d["id"]),
                    "boundary_status": boundary_status(state, d["id"], units)})
    return out


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, state: AppState = Depends(get_state)):
    """Permanently delete a document, its retained original, and everything derived from it.

    The call log is kept (constitution IV), so re-importing the same file reuses cached renderings.
    """
    doc = require_document(state, document_id)
    jobs = state.services.get("jobs")
    unit_ids = [r["id"] for r in state.db.all("SELECT id FROM reading_units WHERE document_id = ?", (document_id,))]
    if jobs is not None and any(jobs.is_active(u) for u in unit_ids):
        raise ApiError(409, "rendering_active", "A chapter of this document is rendering. Pause it first.")
    counts = docs_repo.delete_document(state.db, document_id)
    # Files go after the commit: a failed delete leaves the rows and the files together.
    if doc["original_path"]:
        long_path(state.config.data_dir / Path(doc["original_path"])).unlink(missing_ok=True)
    shutil.rmtree(long_path(state.config.pages_dir / document_id), ignore_errors=True)
    return {"id": document_id, "deleted": True, "rows": counts}


@router.post("/documents/{document_id}/reextract")
def reextract(document_id: str, state: AppState = Depends(get_state)):
    doc = require_document(state, document_id)
    if doc["kind"] != "pdf":
        raise ApiError(422, "not_a_pdf", "Only imported PDFs can be re-extracted.")
    try:
        res = reextract_pdf(state.db, data_dir=state.config.data_dir, document_id=document_id)
    except OriginalMissing as exc:
        raise ApiError(409, "original_missing", str(exc)) from exc
    except (pdf_extract.NoTextLayer, pdf_extract.NotAPdf) as exc:
        raise ApiError(422, "extraction_failed", exc.message) from exc
    except ValueError as exc:
        raise ApiError(409, "reextract_conflict", str(exc)) from exc
    return {"changed": res.changed, "extractor_version": res.extractor_version,
            "previous_version": res.previous_version, "carried_forward": res.carried_forward}


@router.get("/documents/{document_id}")
def get_document(document_id: str, state: AppState = Depends(get_state)):
    d = docs_repo.get_document(state.db, document_id)
    if d is None:
        raise ApiError(404, "not_found", "No such document.")
    ext = docs_repo.latest_extraction(state.db, document_id)
    units = unit_summaries(state, document_id)
    return {"document": document_dict(d), "extraction_warnings": loads(ext["warnings"], []) if ext else [],
            "extractor_version": ext["extractor_version"] if ext else None,
            "page_numbering": d["page_numbering"], "boundary_status": boundary_status(state, document_id, units),
            "units": units}


# --- PDF import, boundaries, pages ----------------------------------------------------------------

from fastapi import File, Query, UploadFile  # noqa: E402
from fastapi.responses import Response  # noqa: E402

from philreader.ingest import pdf_extract  # noqa: E402
from philreader.ingest import pages as pages_mod  # noqa: E402
from philreader.ingest.pdf_import import (  # noqa: E402
    OriginalMissing,
    confirm_boundaries,
    confirmed_is_stale,
    document_blocks,
    import_pdf,
    reextract_pdf,
)

MAX_PDF_BYTES = 300 * 1024 * 1024


class BoundaryIn(BaseModel):
    block_start_id: str
    title: str = Field(default="", max_length=300)
    level: int = Field(default=1, ge=1, le=6)


class BoundariesBody(BaseModel):
    boundaries: list[BoundaryIn] = Field(min_length=1, max_length=2000)


def require_document(state: AppState, document_id: str):
    d = docs_repo.get_document(state.db, document_id)
    if d is None:
        raise ApiError(404, "not_found", "No such document.")
    return d


@router.post("/documents/pdf", status_code=201)
async def post_pdf(file: UploadFile = File(...), state: AppState = Depends(get_state)):
    data = await file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise ApiError(413, "too_large", "The PDF is larger than 300 MB.")
    try:
        res = import_pdf(state.db, state.profile(), originals_dir=state.config.originals_dir, data=data,
                         filename=file.filename or "document.pdf")
    except pdf_extract.NoTextLayer as exc:
        raise ApiError(422, "no_text_layer", exc.message) from exc
    except pdf_extract.NotAPdf as exc:
        raise ApiError(422, "not_a_pdf", exc.message) from exc
    doc = docs_repo.get_document(state.db, res.document_id)
    return {"document": document_dict(doc), "existing": res.existing}


@router.get("/documents/{document_id}/boundaries/proposal")
def get_proposal(document_id: str, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    proposed = docs_repo.latest_boundary_set(state.db, document_id, status="proposed")
    confirmed = docs_repo.latest_boundary_set(state.db, document_id, status="confirmed")
    # After a re-extraction the confirmed boundaries point at the old blocks; the newer proposal
    # (carried forward from them where possible) is what the reader checks and re-confirms.
    reextracted = confirmed_is_stale(state.db, document_id, confirmed)
    if reextracted:
        confirmed = None
    bs = proposed or confirmed
    if bs is None:
        return {"source": "none", "inferred": False, "boundaries": [], "confirmed": None, "reextracted": False}
    pages = {b["id"]: b["page_index"] for b in document_blocks(state.db, document_id)}
    def with_pages(rows):
        return [{**b, "page_index": pages.get(b["block_start_id"])} for b in rows]
    return {"source": bs["source"], "inferred": bool(bs["inferred"]), "boundaries": with_pages(loads(bs["boundaries"])),
            "confirmed": with_pages(loads(confirmed["boundaries"])) if confirmed else None,
            "reextracted": reextracted}


@router.put("/documents/{document_id}/boundaries")
def put_boundaries(document_id: str, body: BoundariesBody, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    try:
        unit_ids = confirm_boundaries(state.db, state.profile(), document_id, [b.model_dump() for b in body.boundaries])
    except ValueError as exc:
        raise ApiError(422, "invalid_boundaries", str(exc)) from exc
    units = [units_repo.get_unit(state.db, u) for u in unit_ids]
    return {"reading_units": [{"id": u["id"], "title": u["title"], "seq": u["seq"], "parent_id": u["parent_id"]}
                              for u in units]}


def _png(state: AppState, document_id: str, file_index: int, dpi: int) -> Response:
    doc = require_document(state, document_id)
    if doc["kind"] != "pdf":
        raise ApiError(404, "not_found", "This document has no pages.")
    try:
        png = pages_mod.page_png(state.config, dict(doc), file_index, dpi)
    except pages_mod.PageNotFound as exc:
        raise ApiError(404, "not_found", "No such page.") from exc
    except ValueError as exc:
        raise ApiError(422, "invalid_dpi", str(exc)) from exc
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/documents/{document_id}/pages/{file_index}/thumbnail")
def page_thumbnail(document_id: str, file_index: int, state: AppState = Depends(get_state)):
    page = state.db.one("SELECT width FROM pages WHERE document_id = ? AND file_index = ?", (document_id, file_index))
    if page is None:
        require_document(state, document_id)
        raise ApiError(404, "not_found", "No such page.")
    return _png(state, document_id, file_index, pages_mod.thumbnail_dpi(page["width"]))


@router.get("/documents/{document_id}/pages/{file_index}/image")
def page_image(document_id: str, file_index: int, dpi: int = Query(150), state: AppState = Depends(get_state)):
    return _png(state, document_id, file_index, dpi)


@router.get("/documents/{document_id}/pages/{file_index}/blocks")
def page_blocks(document_id: str, file_index: int, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    return [{"block_id": b["id"], "seq": b["seq"], "kind": b["kind"], "y": b["y"],
             "preview": b["text"][:90]}
            for b in document_blocks(state.db, document_id)
            if b["page_index"] == file_index and b["kind"] != "note"]


@router.get("/documents/{document_id}/pages")
def list_pages(document_id: str, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    return [{"file_index": p["file_index"], "printed_label": p["printed_label"], "width": p["width"],
             "height": p["height"]} for p in docs_repo.pages_for(state.db, document_id)]
