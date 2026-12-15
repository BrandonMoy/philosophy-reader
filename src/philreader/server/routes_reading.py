"""Reading view: the full unit payload (served offline from storage) and the ndjson stream."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from philreader.checks.run import Checker, catch_up
from philreader.checks.view import add_view_fields
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import units as units_repo
from philreader.render.events import END
from philreader.context import service as context_service
from philreader.db.repo import context as context_repo
from philreader.render import add_notes, rerender
from philreader.render.prompts import UnitContext
from philreader.repair.effective import effective_block, effective_span, localize_terms
from philreader.db.connection import sha256_nfc
from philreader.server.app import ApiError, AppState, get_state

router = APIRouter(prefix="/api")


def footnote_refs(state: AppState, uc: UnitContext, block_id: str, start: int, end: int, offset_map,
                  eff_start: int) -> list[dict[str, Any]]:
    out = []
    for r in units_repo.footnote_refs_for_block(state.db, block_id):
        if not start < r["offset"] <= end:
            continue
        note_chunk = None
        if r["note_block_id"]:
            try:
                note_chunk = uc.block_chunks(r["note_block_id"])[0]["id"]
            except (KeyError, IndexError):
                note_chunk = None
        out.append({"offset": offset_map.to_effective(r["offset"]) - eff_start, "marker": r["marker"], "linked": bool(r["linked"]),
                    "note_block_id": r["note_block_id"], "note_chunk_id": note_chunk})
    return out


def is_stale(chunk: dict[str, Any], shown: dict[str, Any] | None, eb, start: int, end: int) -> bool:
    """A rendering is stale when the effective chunk text differs from the text it was made from (derived, never stored)."""
    if shown is None:
        return False
    a, b = effective_span(eb, start, end)
    made_from = shown.get("source_text_sha256") or chunk["text_sha256"]
    return sha256_nfc(eb.text[a:b]) != made_from


def row_payload(state: AppState, uc: UnitContext, chunk: dict[str, Any], preread: dict[str, Any] | None,
                locators: dict[str, list[dict[str, Any]]], checker: Checker, seen: set[str]) -> dict[str, Any]:
    block = uc.block(chunk["block_id"])
    siblings = uc.block_chunks(chunk["block_id"])
    start, end = uc.chunk_span(chunk["id"])
    label = f"p{block['seq'] + 1}"
    notes = (preread or {}).get("role_notes") or {}
    flags = (preread or {}).get("background_flags") or {}
    flag = flags.get(label)
    shown = renderings_repo.version_detail(state.db, chunk["shown_version_id"]) if chunk["shown_version_id"] else None
    eb = effective_block(state.db, block["id"])          # original text with the corrections in force applied
    a, b = effective_span(eb, start, end)
    m = eb.offset_map
    stale = is_stale(chunk, shown, eb, start, end)
    if shown is not None:
        add_view_fields(state, uc, chunk["id"], shown, seen=seen, checker=checker)
    if shown is not None and stale:
        shown["terms"] = []           # source offsets no longer match the text it was made from (research R8)
    if shown is not None:
        localize_terms(eb, shown["terms"], start, end)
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
            "text": eb.text[a:b],
            "original_text": block["text"][start:end],
            "original_sentences": [{"id": s["id"], "label": s["label"], "start": s["start"] - start,
                                   "end": s["end"] - start} for s in uc.chunk_sentences(chunk["id"])],
            "sentences": [{"id": s["id"], "label": s["label"], "start": m.to_effective(s["start"]) - a,
                           "end": m.to_effective(s["end"], end=True) - a}
                          for s in uc.chunk_sentences(chunk["id"])],
            "marks": [{**mk.as_dict(), "start": max(mk.start, a) - a, "end": min(mk.end, b) - a}
                      for mk in eb.marks if mk.start < b and mk.end > a],
            "footnote_refs": footnote_refs(state, uc, block["id"], start, end, m, a),
            "locators": [{**loc, "offset": m.to_effective(loc["offset"]) - a} for loc in block_locs
                         if start <= loc["offset"] < end],
            "margin_locators": [{"display": ml["display"], "offset": m.to_effective(ml["offset"]) - a}
                                for ml in units_repo.margin_locators_for_block(state.db, block["id"])
                                if start <= ml["offset"] < end or (ml["offset"] == end and end == len(block["text"]))],
        },
        "stale": stale,
        "covers_uncertain": [{"original": mk.original, "suggestion": mk.suggestion}
                             for mk in eb.marks if mk.kind == "uncertain" and mk.status == "uncertain"
                             and mk.start < b and mk.end > a] if shown else [],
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
    catch_up(state, uc)  # stored renderings without results are checked now, with no model call (FR-019)
    checker = Checker(state, uc)
    seen: dict[str, set[str]] = {}  # per paragraph: what an earlier row already glosses
    rows = [row_payload(state, uc, c, preread, locators, checker, seen.setdefault(c["block_id"], set()))
            for c in uc.chunks]
    return {
        "unit": {"id": unit_id, "title": uc.unit["title"], "document_id": doc["id"], "document_title": doc["title"],
                 "document_kind": doc["kind"], "page_numbering": doc["page_numbering"],
                 "prev_unit_id": siblings[idx - 1] if idx > 0 else None,
                 "next_unit_id": siblings[idx + 1] if idx + 1 < len(siblings) else None},
        "preread": None if preread is None else {"id": preread["id"], "status": preread["status"],
                                                 "outline": preread["outline"]},
        "active": bool(jobs and jobs.is_active(unit_id)),
        "rows": rows,
        "stale_count": sum(1 for r in rows if r["stale"]),
        "failed_count": len(rerender.eligible(state, uc)),
        "rows_without_notes": len(add_notes.eligible(state, uc)),
        "context": [context_service.layer_payload(state, uc, layer)
                    for layer in context_repo.layers_for_unit(state.db, unit_id)],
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
