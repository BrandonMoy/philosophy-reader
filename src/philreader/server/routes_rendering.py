"""Rendering endpoints: estimate, render, resume (and per-chunk actions, added by later stories)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from philreader.db.repo import documents as docs_repo
from philreader.db.repo import units as units_repo
from philreader.render.client import AnthropicClient
from philreader.render.cost import unit_estimate
from philreader.server.app import ApiError, AppState, get_state

router = APIRouter(prefix="/api")


class EstimateBody(BaseModel):
    scope: str = "unit"


class RenderBody(BaseModel):
    estimate_id: str | None = None


def require_unit(state: AppState, unit_id: str):
    unit = units_repo.get_unit(state.db, unit_id)
    if unit is None:
        raise ApiError(404, "not_found", "No such reading unit.")
    confirmed = docs_repo.latest_boundary_set(state.db, unit["document_id"], status="confirmed")
    if confirmed is None or confirmed["id"] != unit["boundary_set_id"]:
        raise ApiError(409, "boundaries_unconfirmed",
                       "Confirm the chapter boundaries for this document before rendering.")
    return unit


def require_model_access(state: AppState) -> None:
    if isinstance(state.client, AnthropicClient) and not state.key_check():
        raise ApiError(400, "no_key", "No API key is stored. Run `uv run philreader set-key`, then try again.")


OFFLINE_MESSAGE = "This needs an internet connection; everything already rendered is still readable."


async def ensure_online(state: AppState) -> None:
    """Probe the provider (a model list call; no tokens) before starting metered work."""
    import asyncio

    from philreader.render.client import ModelError

    try:
        await asyncio.wait_for(state.client.list_models(), timeout=15)
    except (ModelError, asyncio.TimeoutError, OSError) as err:
        kind = getattr(err, "kind", "offline")
        if kind in ("offline", "server", "rate_limited") or not isinstance(err, ModelError):
            state.online = False
            raise ApiError(503, "offline", OFFLINE_MESSAGE, retryable=True) from err
        if kind in ("auth", "no_key"):
            raise ApiError(400, "no_key" if kind == "no_key" else "auth", err.message) from err
        raise ApiError(502, kind, err.message, retryable=err.retryable) from err
    state.online = True


def estimates(state: AppState):
    from philreader.render.cost import EstimateStore

    return state.services.setdefault("estimates", EstimateStore())


@router.post("/units/{unit_id}/render/estimate")
def post_estimate(unit_id: str, body: EstimateBody | None = None, state: AppState = Depends(get_state)):
    require_unit(state, unit_id)
    est = unit_estimate(state, unit_id)
    store = estimates(state)
    est_id = store.add(unit_id, est)
    return {"estimate_id": est_id, "chunks_total": est["chunks_total"], "chunks_cached": est["chunks_cached"],
            "requests": est["requests"], "est_usd_low": est["est_usd_low"], "est_usd_high": est["est_usd_high"],
            "model": est["model"], "includes_preread": est["includes_preread"],
            "expires_at": datetime.fromtimestamp(store.expires_at(est_id), UTC).isoformat()}


async def _start(state: AppState, unit_id: str, body: RenderBody | None):
    require_unit(state, unit_id)
    est = unit_estimate(state, unit_id)
    pending = est["chunks_total"] - est["chunks_cached"]
    estimate_used: dict = est
    confirmed = False
    if pending > 1:
        store = estimates(state)
        check = store.check(body.estimate_id if body else None, unit_id)
        if check == "missing":
            raise ApiError(409, "estimate_required",
                           "Rendering more than one paragraph needs a cost estimate first; confirm the estimate.")
        if check == "expired":
            raise ApiError(409, "estimate_expired", "The estimate is more than 10 minutes old; request a new one.")
        estimate_used = store.get(body.estimate_id)
        confirmed = True
    if pending > 0:
        require_model_access(state)
        await ensure_online(state)
    job_id = state.services["jobs"].start_unit(unit_id, estimate_used, confirmed)
    return {"job_id": job_id}


@router.post("/units/{unit_id}/render", status_code=202)
async def post_render(unit_id: str, body: RenderBody | None = None, state: AppState = Depends(get_state)):
    return await _start(state, unit_id, body)


@router.post("/units/{unit_id}/render/resume", status_code=202)
async def post_resume(unit_id: str, body: RenderBody | None = None, state: AppState = Depends(get_state)):
    return await _start(state, unit_id, body)


# --- check results and rendering failing rows again (specs/003) ----------------------------------

@router.get("/versions/{version_id}/quality")
def get_quality(version_id: str, state: AppState = Depends(get_state)):
    from philreader.db.connection import loads
    from philreader.db.repo import quality_checks as quality_repo
    from philreader.db.repo import renderings as renderings_repo

    row = renderings_repo.get_version_row(state.db, version_id)
    quality = None if row is None else quality_repo.get_quality(state.db, version_id)
    if quality is None:
        raise ApiError(404, "not_found", "No check results for that version.")

    def term(entry_id: str) -> str:
        found = state.db.one("SELECT term FROM glossary_entry_versions WHERE entry_id = ? ORDER BY seq DESC LIMIT 1",
                             (entry_id,))
        return entry_id if found is None else found["term"]

    for key in ("missing_glosses", "violations"):
        quality[key] = [{**item, "term": term(item["entry_id"])} if item.get("entry_id") else item
                        for item in quality[key]]
    for key in ("unglossed_entries", "ordinary_sense"):
        quality[key] = [term(entry_id) for entry_id in quality[key]]

    versions = renderings_repo.versions_for_chunk(state.db, row["chunk_id"])
    retries = [v for v in versions if loads(v["request"], {}).get("kind") == "quality_retry"]
    first_id = row["based_on_version_id"] if loads(row["request"], {}).get("kind") == "quality_retry" else version_id
    chain = [v for v in versions if v["id"] == first_id] + [v for v in retries if v["based_on_version_id"] == first_id]
    quality["attempts"] = [{"version_id": v["id"], "seq": v["seq"],
                            "flags": (quality_repo.get_quality(state.db, v["id"]) or {}).get("flags", [])}
                           for v in chain]
    return quality


class RerenderBody(BaseModel):
    estimate_id: str | None = None


def _rerender_key(unit_id: str) -> str:
    return f"rerender:{unit_id}"


@router.post("/units/{unit_id}/rerender-failed/estimate")
def post_rerender_estimate(unit_id: str, state: AppState = Depends(get_state)):
    from philreader.render import rerender
    from philreader.render.prompts import UnitContext

    require_unit(state, unit_id)
    est = rerender.estimate(state, UnitContext.load(state.db, unit_id))
    store = estimates(state)
    est_id = store.add(_rerender_key(unit_id), est)
    return {"estimate_id": est_id, "rows": len(est["rows"]), "rows_cached": est["chunks_cached"],
            "est_usd_low": est["est_usd_low"], "est_usd_high": est["est_usd_high"], "model": est["model"],
            "expires_at": datetime.fromtimestamp(store.expires_at(est_id), UTC).isoformat()}


@router.post("/units/{unit_id}/rerender-failed", status_code=202)
async def post_rerender(unit_id: str, body: RerenderBody | None = None, state: AppState = Depends(get_state)):
    from philreader.render import rerender

    require_unit(state, unit_id)
    store = estimates(state)
    est_id = body.estimate_id if body else None
    check = store.check(est_id, _rerender_key(unit_id))
    if check == "missing":
        raise ApiError(409, "estimate_required",
                       "Rendering rows again needs a cost estimate first; confirm the estimate.")
    if check == "expired":
        raise ApiError(409, "estimate_expired", "The estimate is more than 10 minutes old; request a new one.")
    est = store.get(est_id)
    jobs = state.services["jobs"]
    task = jobs.unit_tasks.get(unit_id)
    if (task is not None and not task.done()) or jobs.busy_chunks() & {c for c, _ in est["rows"]}:
        raise ApiError(409, "busy", "This chapter is already being rendered.")
    if len(est["rows"]) > est["chunks_cached"]:
        require_model_access(state)
        await ensure_online(state)
    job_id = jobs.start_unit(unit_id, est, True,
                             work=lambda emit, job_id: rerender.run(state, unit_id, est["rows"], emit=emit,
                                                                    job_id=job_id))
    return {"job_id": job_id}


# --- notes for rows rendered before they existed (specs/004) -------------------------------------

def _add_notes_key(unit_id: str) -> str:
    return f"add-notes:{unit_id}"


@router.post("/units/{unit_id}/add-notes/estimate")
def post_add_notes_estimate(unit_id: str, state: AppState = Depends(get_state)):
    from philreader.render import add_notes
    from philreader.render.prompts import UnitContext

    require_unit(state, unit_id)
    est = add_notes.estimate(state, UnitContext.load(state.db, unit_id))
    store = estimates(state)
    est_id = store.add(_add_notes_key(unit_id), est)
    return {"estimate_id": est_id, "chunks_total": est["chunks_total"], "chunks_cached": est["chunks_cached"],
            "requests": est["requests"], "est_usd_low": est["est_usd_low"], "est_usd_high": est["est_usd_high"],
            "model": est["model"], "includes_preread": False,
            "expires_at": datetime.fromtimestamp(store.expires_at(est_id), UTC).isoformat()}


@router.post("/units/{unit_id}/add-notes", status_code=202)
async def post_add_notes(unit_id: str, body: RerenderBody | None = None, state: AppState = Depends(get_state)):
    from philreader.render import add_notes

    require_unit(state, unit_id)
    store = estimates(state)
    est_id = body.estimate_id if body else None
    check = store.check(est_id, _add_notes_key(unit_id))
    if check == "missing":
        raise ApiError(409, "estimate_required", "Adding notes needs a cost estimate first; confirm the estimate.")
    if check == "expired":
        raise ApiError(409, "estimate_expired", "The estimate is more than 10 minutes old; request a new one.")
    est = store.get(est_id)
    jobs = state.services["jobs"]
    task = jobs.unit_tasks.get(unit_id)
    if (task is not None and not task.done()) or jobs.busy_chunks() & set(est["rows"]):
        raise ApiError(409, "busy", "This chapter is already being rendered.")
    if len(est["rows"]) > est["chunks_cached"]:
        require_model_access(state)
        await ensure_online(state)
    job_id = jobs.start_unit(unit_id, est, True,
                             work=lambda emit, job_id: add_notes.run(state, unit_id, est["rows"], emit=emit,
                                                                     job_id=job_id))
    return {"job_id": job_id}


@router.get("/chunks/{chunk_id}/versions")
def list_versions(chunk_id: str, state: AppState = Depends(get_state)):
    from philreader.db.connection import loads
    from philreader.db.repo import chunks as chunks_repo
    from philreader.db.repo import renderings as renderings_repo

    if chunks_repo.get_chunk(state.db, chunk_id) is None:
        raise ApiError(404, "not_found", "No such chunk.")
    return [{"id": v["id"], "seq": v["seq"], "author": v["author"], "request": loads(v["request"], {}),
             "created_at": v["created_at"], "based_on_version_id": v["based_on_version_id"]}
            for v in renderings_repo.versions_for_chunk(state.db, chunk_id)]


# --- per-chunk actions --------------------------------------------------------------------------

class RegenerateBody(BaseModel):
    preset: str | None = None
    hint: str | None = Field(default=None, max_length=500)


def require_chunk(state: AppState, chunk_id: str):
    from philreader.db.repo import chunks as chunks_repo

    chunk = chunks_repo.get_chunk(state.db, chunk_id)
    if chunk is None:
        raise ApiError(404, "not_found", "No such chunk.")
    require_unit(state, chunk["reading_unit_id"])
    return chunk


def single_chunk_estimate(state: AppState, chunk) -> float:
    from philreader.render.cost import (EstimateInputs, THINKING_ALLOWANCE, estimate_cost, feedback_chars, price_for,
                                        token_ratio)
    from philreader.render.prompts import UnitContext, block_b, chunk_system

    profile = state.profile()
    uc = UnitContext.load(state.db, chunk["reading_unit_id"])
    inp = EstimateInputs(
        system_chars=len(chunk_system(profile)), prefix_chars=len(uc.chapter_text()) + 500,
        preread_system_chars=0, include_preread=False, preread_output_tokens=0,
        requests=[(len(block_b(profile, uc, [chunk["id"]], [], None, None, None)), len(uc.chunk_text(chunk["id"])))],
        chunks_total=1, chunks_cached=0,
        thinking_allowance=THINKING_ALLOWANCE.get(profile.model.render_effort, 1500), preread_thinking_allowance=0,
        retry_feedback_chars=feedback_chars(profile))
    model = state.resolver().current() or profile.model.family
    return round(estimate_cost(inp, price_for(state.pricing, model), token_ratio(state.db))["est_usd_mid"], 4)


async def start_chunk(state: AppState, chunk, work_factory) -> dict:
    jobs = state.services["jobs"]
    if chunk["id"] in jobs.busy_chunks() or jobs.unit_tasks.get(chunk["reading_unit_id"]) and \
            not jobs.unit_tasks[chunk["reading_unit_id"]].done():
        raise ApiError(409, "busy", "This row is already being rendered.")
    require_model_access(state)
    await ensure_online(state)
    est = single_chunk_estimate(state, chunk)
    jobs.start_chunk_work(chunk["reading_unit_id"], chunk["id"], work_factory)
    return {"chunk_id": chunk["id"], "status": "pending", "est_usd": est}


@router.post("/chunks/{chunk_id}/regenerate", status_code=202)
async def post_regenerate(chunk_id: str, body: RegenerateBody | None = None, state: AppState = Depends(get_state)):
    from philreader.render.chunk_render import regenerate

    chunk = require_chunk(state, chunk_id)
    body = body or RegenerateBody()
    if body.preset:
        try:
            state.profile().preset(body.preset)
        except KeyError as exc:
            raise ApiError(422, "unknown_preset", f"Unknown preset {body.preset!r}.") from exc
    hint = (body.hint or "").strip() or None
    return await start_chunk(state, chunk, lambda emit: regenerate(state, chunk_id, emit=emit, preset=body.preset,
                                                             hint=hint))


@router.post("/chunks/{chunk_id}/retry", status_code=202)
async def post_retry(chunk_id: str, state: AppState = Depends(get_state)):
    from philreader.render.chunk_render import regenerate

    chunk = require_chunk(state, chunk_id)
    return await start_chunk(state, chunk, lambda emit: regenerate(state, chunk_id, emit=emit, request_kind="retry"))


@router.post("/chunks/{chunk_id}/sentences/{rendered_sentence_id}/regenerate", status_code=202)
async def post_sentence_regenerate(chunk_id: str, rendered_sentence_id: str, body: RegenerateBody | None = None,
                                   state: AppState = Depends(get_state)):
    from philreader.db.repo import renderings as renderings_repo
    from philreader.render.chunk_render import regenerate_sentence

    chunk = require_chunk(state, chunk_id)
    shown = renderings_repo.version_detail(state.db, chunk["shown_version_id"]) if chunk["shown_version_id"] else None
    if shown is None or not any(s["id"] == rendered_sentence_id for s in shown["sentences"]):
        raise ApiError(404, "not_found", "That sentence is not part of the version shown in this row.")
    body = body or RegenerateBody()
    if body.preset:
        try:
            state.profile().preset(body.preset)
        except KeyError as exc:
            raise ApiError(422, "unknown_preset", f"Unknown preset {body.preset!r}.") from exc
    hint = (body.hint or "").strip() or None
    return await start_chunk(state, chunk, lambda emit: regenerate_sentence(
        state, chunk_id, rendered_sentence_id, emit=emit, preset=body.preset, hint=hint))


@router.get("/chunks/{chunk_id}/versions/{version_id}")
def get_version(chunk_id: str, version_id: str, state: AppState = Depends(get_state)):
    from philreader.db.repo import renderings as renderings_repo

    row = renderings_repo.get_version_row(state.db, version_id)
    if row is None or row["chunk_id"] != chunk_id:
        raise ApiError(404, "not_found", "No such version for this row.")
    return chunk_relative(state, chunk_id, renderings_repo.version_detail(state.db, version_id))


def chunk_relative(state: AppState, chunk_id: str, detail: dict) -> dict:
    """What a version looks like to the reading view: chunk-relative term offsets, check flags, glosses."""
    from philreader.checks.view import add_view_fields
    from philreader.render.prompts import UnitContext
    from philreader.repair.effective import chunk_original_span, effective_block, localize_terms

    uc = UnitContext.load(state.db, state.db.one(
        """SELECT b.reading_unit_id AS u FROM chunks c JOIN blocks b ON b.id = c.block_id
           WHERE c.id = ?""", (chunk_id,))["u"])
    add_view_fields(state, uc, chunk_id, detail)
    block_id, start, end = chunk_original_span(state.db, chunk_id)
    localize_terms(effective_block(state.db, block_id), detail["terms"], start, end)
    return detail


class ShownBody(BaseModel):
    version_id: str


async def _emit_ready(state: AppState, chunk) -> None:
    from philreader.db.repo import chunks as chunks_repo
    from philreader.db.repo import renderings as renderings_repo

    fresh = chunks_repo.get_chunk(state.db, chunk["id"])
    bus = state.services["jobs"].hub.bus(chunk["reading_unit_id"])
    bus.begin()
    bus.emit({"type": "chunk_ready", "chunk_id": chunk["id"],
              "shown_version": chunk_relative(state, chunk["id"],
                                              renderings_repo.version_detail(state.db, fresh["shown_version_id"]))})
    bus.end()


@router.put("/chunks/{chunk_id}/shown-version")
async def put_shown_version(chunk_id: str, body: ShownBody, state: AppState = Depends(get_state)):
    from philreader.db.repo import chunks as chunks_repo
    from philreader.db.repo import renderings as renderings_repo

    chunk = require_chunk(state, chunk_id)
    row = renderings_repo.get_version_row(state.db, body.version_id)
    if row is None or row["chunk_id"] != chunk_id:
        raise ApiError(422, "invalid_version", "That version does not belong to this row.")
    if chunk["id"] in state.services["jobs"].busy_chunks():
        raise ApiError(409, "busy", "This row is being rendered; wait until it finishes.")
    chunks_repo.mark_ready(state.db, chunk_id, body.version_id)
    await _emit_ready(state, chunk)
    return {"chunk_id": chunk_id, "shown_version_id": body.version_id}


class SentenceEdit(BaseModel):
    rendered_sentence_id: str
    text: str = Field(max_length=20000)


class EditBody(BaseModel):
    based_on_version_id: str
    sentence_edits: list[SentenceEdit] = Field(min_length=1)


@router.post("/chunks/{chunk_id}/versions", status_code=201)
async def post_user_version(chunk_id: str, body: EditBody, state: AppState = Depends(get_state)):
    from philreader.db.repo import renderings as renderings_repo
    from philreader.render.edits import EditRejected, create_user_version

    chunk = require_chunk(state, chunk_id)
    if chunk["id"] in state.services["jobs"].busy_chunks():
        raise ApiError(409, "busy", "This row is being rendered; wait until it finishes.")
    try:
        v = create_user_version(state.db, chunk_id, body.based_on_version_id,
                                [e.model_dump() for e in body.sentence_edits])
    except EditRejected as exc:
        raise ApiError(422, "invalid_edit", str(exc)) from exc
    await _emit_ready(state, chunk)
    return {"version": chunk_relative(state, chunk_id, renderings_repo.version_detail(state.db, v["id"]))}


AI_NOTE = "[AI-generated plain-English rendering — Philosophy Reader]"
AI_NOTE_EDITED = "[AI-generated plain-English rendering — Philosophy Reader — edited by reader]"


@router.get("/chunks/{chunk_id}/copy-text")
def copy_text(chunk_id: str, version_id: str | None = None, state: AppState = Depends(get_state)):
    from philreader.db.repo import chunks as chunks_repo
    from philreader.db.repo import renderings as renderings_repo

    chunk = chunks_repo.get_chunk(state.db, chunk_id)
    if chunk is None:
        raise ApiError(404, "not_found", "No such chunk.")
    vid = version_id or chunk["shown_version_id"]
    row = renderings_repo.get_version_row(state.db, vid) if vid else None
    if row is None or row["chunk_id"] != chunk_id:
        raise ApiError(404, "not_found", "No rendering to copy.")
    detail = renderings_repo.version_detail(state.db, vid)
    edited = any(s["author"] == "user" for s in detail["sentences"])
    return {"text": f"{detail['text']}\n\n{AI_NOTE_EDITED if edited else AI_NOTE}"}


@router.post("/chunks/{chunk_id}/background")
async def post_background(chunk_id: str, state: AppState = Depends(get_state)):
    from philreader.render import background
    from philreader.render.cache import InvalidOutput
    from philreader.render.client import ModelError

    require_chunk(state, chunk_id)
    try:
        note = await background.get_or_create(state, chunk_id)
    except background.NoBackground as exc:
        raise ApiError(404, "no_background", "No background was flagged for this row.") from exc
    except ModelError as err:
        if err.kind == "offline":
            raise ApiError(503, "offline", err.message, retryable=True) from err
        raise ApiError(502, err.kind, err.message, retryable=err.retryable) from err
    except InvalidOutput as exc:
        raise ApiError(502, "invalid_output", "The background note could not be generated; try again.",
                       retryable=True) from exc
    return {"note": note}
