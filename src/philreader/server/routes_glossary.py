"""Glossary endpoints (contracts/http-api.md § Glossary)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from philreader.db.repo import documents as docs_repo
from philreader.db.repo import glossary as repo
from philreader.db.repo import units as units_repo
from philreader.glossary import service
from philreader.render.terms import find_surface_forms
from philreader.repair.effective import (chunk_original_span, effective_block, effective_span,
                                         localize_terms)
from philreader.server.app import ApiError, AppState, get_state

router = APIRouter(prefix="/api")


Kind = Literal["term", "special_sense", "foreign"]
Confusables = list[Annotated[str, Field(max_length=service.MAX_CONFUSABLE)]]


class EntryCreate(BaseModel):
    term: str = Field(min_length=1, max_length=200)
    gloss: str = Field(default="", max_length=4000)
    rendered_as: str | None = Field(default=None, max_length=200)
    surface_forms: list[str] | None = None
    kind: Kind = "term"
    confusable_with: Confusables | None = None


class EntryPatch(BaseModel):
    term: str | None = Field(default=None, min_length=1, max_length=200)
    gloss: str | None = Field(default=None, max_length=4000)
    rendered_as: str | None = Field(default=None, min_length=1, max_length=200)
    surface_forms: list[str] | None = None
    kind: Kind | None = None
    confusable_with: Confusables | None = None


def entry_summary(e: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    return {"entry_id": e["entry_id"], "term": e["term"], "gloss": e["gloss"], "rendered_as": e["rendered_as"],
            "surface_forms": e["surface_forms"], "origin": e["origin"], "state": e["state"],
            "kind": e["kind"], "confusable_with": e["confusable_with"],
            "version_id": e["version_id"], "occurrence_count": counts.get(e["entry_id"], 0)}


def notify(state: AppState, document_id: str, entry_ids: list[str]) -> None:
    jobs = state.services.get("jobs")
    if not jobs:
        return
    bs = docs_repo.latest_boundary_set(state.db, document_id, status="confirmed")
    if bs is None:
        return
    for u in units_repo.units_for_set(state.db, bs["id"]):
        bus = jobs.hub.bus(u["id"])
        bus.begin()
        bus.emit({"type": "glossary_changed", "entry_ids": entry_ids})
        bus.end()


def page_display_for(state: AppState, block_id: str, offset: int) -> str | None:
    rows = state.db.all("SELECT offset, display FROM locators WHERE block_id = ? AND scheme = 'page' "
                        "ORDER BY offset", (block_id,))
    display = None
    for r in rows:
        if r["offset"] <= offset:
            display = r["display"]
    return display


@router.get("/documents/{document_id}/glossary")
def list_glossary(document_id: str, state: AppState = Depends(get_state)):
    if docs_repo.get_document(state.db, document_id) is None:
        raise ApiError(404, "not_found", "No such document.")
    counts = repo.occurrence_counts(state.db, document_id)
    return [entry_summary(e, counts) for e in service.current_entries(state.db, document_id)]


@router.get("/glossary/{entry_id}")
def get_entry(entry_id: str, state: AppState = Depends(get_state)):
    entry = repo.get_entry(state.db, entry_id)
    if entry is None:
        raise ApiError(404, "not_found", "No such glossary entry.")
    cur = repo.current_version(state.db, entry_id)
    occurrences = []
    for o in repo.occurrences(state.db, entry_id):
        block = state.db.one("SELECT block_id FROM source_sentences WHERE id = ?", (o["source_sentence_id"],))
        _, start, end = chunk_original_span(state.db, o["chunk_id"])
        offsets = {"s_start": o["s_start"], "s_end": o["s_end"]}
        localize_terms(effective_block(state.db, block["block_id"]), [offsets], start, end)
        occurrences.append({
            "chunk_id": o["chunk_id"], "rendering_version_id": o["rendering_version_id"],
            "rendered_sentence_id": o["rendered_sentence_id"], "r_start": o["r_start"], "r_end": o["r_end"],
            "source_sentence_id": o["source_sentence_id"], **offsets,
            "page_display": page_display_for(state, block["block_id"], o["s_start"]),
        })
    # Deterministic surface-form scan of the source (where the term occurs, rendered or not).
    matches = []
    bs = docs_repo.latest_boundary_set(state.db, entry["document_id"], status="confirmed")
    if bs is not None and cur is not None:
        for u in units_repo.units_for_set(state.db, bs["id"]):
            for s in units_repo.sentences_for_unit(state.db, u["id"]):
                block = units_repo.get_block(state.db, s["block_id"])
                eb = effective_block(state.db, block["id"])      # search the corrected text ...
                first, last = effective_span(eb, s["start"], s["end"])
                for a, b in find_surface_forms(cur["surface_forms"], eb.text[first:last]):
                    a = eb.offset_map.to_original(first + a)          # ... and report original positions
                    b = eb.offset_map.to_original(first + b, end=True)
                    matches.append({"unit_id": u["id"], "source_sentence_id": s["id"], "label": s["label"],
                                    "s_start": a, "s_end": b,
                                    "page_display": page_display_for(state, s["block_id"], a)})
    return {
        "entry_id": entry_id, "document_id": entry["document_id"], "key": entry["key"],
        "term": cur["term"], "gloss": cur["gloss"], "rendered_as": cur["rendered_as"],
        "surface_forms": cur["surface_forms"], "origin": cur["origin"], "state": cur["state"],
        "kind": cur["kind"], "confusable_with": cur["confusable_with"],
        "versions": [{"id": v["id"], "seq": v["seq"], "term": v["term"], "gloss": v["gloss"],
                      "rendered_as": v["rendered_as"], "surface_forms": v["surface_forms"], "origin": v["origin"],
                      "state": v["state"], "kind": v["kind"], "confusable_with": v["confusable_with"],
                      "created_at": v["created_at"]} for v in repo.versions(state.db, entry_id)],
        "occurrences": occurrences,
        "source_matches": matches,
    }


@router.post("/documents/{document_id}/glossary", status_code=201)
async def create_entry(document_id: str, body: EntryCreate, state: AppState = Depends(get_state)):
    if docs_repo.get_document(state.db, document_id) is None:
        raise ApiError(404, "not_found", "No such document.")
    try:
        eid = service.create_entry(state.db, document_id, term=body.term, gloss=body.gloss,
                                   rendered_as=body.rendered_as, surface_forms=body.surface_forms,
                                   kind=body.kind, confusable_with=body.confusable_with)
    except ValueError as exc:
        raise ApiError(422, "invalid_entry", str(exc)) from exc
    notify(state, document_id, [eid])
    cur = repo.current_version(state.db, eid)
    return {"entry_id": eid, "term": cur["term"], "origin": cur["origin"], "version_id": cur["id"]}


@router.patch("/glossary/{entry_id}")
async def patch_entry(entry_id: str, body: EntryPatch, state: AppState = Depends(get_state)):
    entry = repo.get_entry(state.db, entry_id)
    if entry is None:
        raise ApiError(404, "not_found", "No such glossary entry.")
    try:
        vid = service.edit_entry(state.db, entry_id, **body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise ApiError(422, "invalid_entry", str(exc)) from exc
    notify(state, entry["document_id"], [entry_id])
    return {"entry_id": entry_id, "version_id": vid, "origin": "user"}


@router.delete("/glossary/{entry_id}")
async def delete_entry(entry_id: str, state: AppState = Depends(get_state)):
    entry = repo.get_entry(state.db, entry_id)
    if entry is None:
        raise ApiError(404, "not_found", "No such glossary entry.")
    vid = service.remove_entry(state.db, entry_id)
    notify(state, entry["document_id"], [entry_id])
    return {"entry_id": entry_id, "version_id": vid, "state": "removed"}
