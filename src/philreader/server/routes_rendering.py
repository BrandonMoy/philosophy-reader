"""Rendering endpoints: estimate, render, resume (and per-chunk actions, added by later stories)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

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


def _start(state: AppState, unit_id: str, body: RenderBody | None):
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
    job_id = state.services["jobs"].start_unit(unit_id, estimate_used, confirmed)
    return {"job_id": job_id}


@router.post("/units/{unit_id}/render", status_code=202)
async def post_render(unit_id: str, body: RenderBody | None = None, state: AppState = Depends(get_state)):
    return _start(state, unit_id, body)


@router.post("/units/{unit_id}/render/resume", status_code=202)
async def post_resume(unit_id: str, body: RenderBody | None = None, state: AppState = Depends(get_state)):
    return _start(state, unit_id, body)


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
