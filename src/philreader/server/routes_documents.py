"""Documents, import, and library endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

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


@router.get("/documents")
def list_documents(state: AppState = Depends(get_state)):
    out = []
    for d in docs_repo.list_documents(state.db):
        units = unit_summaries(state, d["id"])
        out.append({**document_dict(d),
                    "units_rendered": sum(1 for u in units if u["chunks_total"] and u["chunks_ready"] == u["chunks_total"]),
                    "units_total": len(units), "units": units,
                    "boundary_status": "confirmed" if units else "proposed"})
    return out


@router.get("/documents/{document_id}")
def get_document(document_id: str, state: AppState = Depends(get_state)):
    d = docs_repo.get_document(state.db, document_id)
    if d is None:
        raise ApiError(404, "not_found", "No such document.")
    ext = docs_repo.latest_extraction(state.db, document_id)
    units = unit_summaries(state, document_id)
    return {"document": document_dict(d), "extraction_warnings": loads(ext["warnings"], []) if ext else [],
            "page_numbering": d["page_numbering"], "boundary_status": "confirmed" if units else "proposed",
            "units": units}
