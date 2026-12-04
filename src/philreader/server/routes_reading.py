"""Reading view: the full unit payload (served offline from storage) and the ndjson stream."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from philreader.db.repo import documents as docs_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import units as units_repo
from philreader.render.events import END
from philreader.render.prompts import UnitContext
from philreader.server.app import ApiError, AppState, get_state

router = APIRouter(prefix="/api")


def row_payload(state: AppState, uc: UnitContext, chunk: dict[str, Any], preread: dict[str, Any] | None,
                locators: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    block = uc.block(chunk["block_id"])
    siblings = uc.block_chunks(chunk["block_id"])
    start, end = uc.chunk_span(chunk["id"])
    label = f"p{block['seq'] + 1}"
    notes = (preread or {}).get("role_notes") or {}
    flags = (preread or {}).get("background_flags") or {}
    flag = flags.get(label)
    shown = renderings_repo.version_detail(state.db, chunk["shown_version_id"]) if chunk["shown_version_id"] else None
    if shown is not None:
        # Term source offsets are block offsets; the UI works chunk-relative.
        for t in shown["terms"]:
            t["s_start"] -= start
            t["s_end"] -= start
    block_locs = locators.get(block["id"], [])
    at_start = [loc for loc in block_locs if loc["offset"] <= start]
    page = at_start[-1] if at_start else None
    return {
        "chunk_id": chunk["id"],
        "page": None if page is None else {"file_index": page["file_index"], "display": page["display"]},
        "block_id": block["id"],
        "block_kind": block["kind"],
        "block_label": label,
        "chunk_label": uc.chunk_label(chunk["id"]),
        "part_of_split": bool(chunk["part_of_split"]),
        "split_index": chunk["seq"],
        "split_count": len(siblings),
        "role_note": notes.get(label),
        "background": {"available": flag is not None, "topic": flag["topic"] if flag else None},
        "source": {
            "text": block["text"][start:end],
            "sentences": [{"id": s["id"], "label": s["label"], "start": s["start"] - start, "end": s["end"] - start}
                          for s in uc.chunk_sentences(chunk["id"])],
            "locators": [{**loc, "offset": loc["offset"] - start} for loc in block_locs
                         if start <= loc["offset"] < end],
        },
        "status": chunk["status"],
        "failure_reason": chunk["failure_reason"],
        "shown_version": shown,
    }


def unit_payload(state: AppState, unit_id: str) -> dict[str, Any]:
    try:
        uc = UnitContext.load(state.db, unit_id)
    except KeyError as exc:
        raise ApiError(404, "not_found", "No such reading unit.") from exc
    doc = docs_repo.get_document(state.db, uc.unit["document_id"])
    preread = renderings_repo.latest_preread(state.db, unit_id, status="ready") \
        or renderings_repo.latest_preread(state.db, unit_id)
    locators: dict[str, list[dict[str, Any]]] = {}
    for loc in units_repo.locators_for_unit(state.db, unit_id):
        locators.setdefault(loc["block_id"], []).append(
            {"offset": loc["offset"], "scheme": loc["scheme"], "display": loc["display"],
             "file_index": loc["file_index"]})
    siblings = [u["id"] for u in units_repo.units_for_set(state.db, uc.unit["boundary_set_id"])]
    idx = siblings.index(unit_id)
    jobs = state.services.get("jobs")
    return {
        "unit": {"id": unit_id, "title": uc.unit["title"], "document_id": doc["id"], "document_title": doc["title"],
                 "document_kind": doc["kind"], "page_numbering": doc["page_numbering"],
                 "prev_unit_id": siblings[idx - 1] if idx > 0 else None,
                 "next_unit_id": siblings[idx + 1] if idx + 1 < len(siblings) else None},
        "preread": None if preread is None else {"id": preread["id"], "status": preread["status"],
                                                 "outline": preread["outline"]},
        "active": bool(jobs and jobs.is_active(unit_id)),
        "rows": [row_payload(state, uc, c, preread, locators) for c in uc.chunks],
    }


@router.get("/units/{unit_id}")
def get_unit(unit_id: str, state: AppState = Depends(get_state)):
    return unit_payload(state, unit_id)


@router.get("/units/{unit_id}/stream")
async def stream(unit_id: str, request: Request, state: AppState = Depends(get_state)):
    if units_repo.get_unit(state.db, unit_id) is None:
        raise ApiError(404, "not_found", "No such reading unit.")
    bus = state.services["jobs"].hub.bus(unit_id)
    queue = bus.subscribe()

    async def gen():
        try:
            while True:
                event = await queue.get()
                if event is END:
                    break
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="application/x-ndjson")
