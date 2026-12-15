"""Context levels beside the focus view (specs/004 contracts/http-api.md "Context levels")."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from philreader.context import service
from philreader.db.repo import documents as docs_repo
from philreader.render.cache import InvalidOutput
from philreader.render.client import ModelError
from philreader.render.prompts import UnitContext
from philreader.server.app import ApiError, AppState, get_state
from philreader.server.routes_rendering import ensure_online, estimates, require_model_access, require_unit
from philreader.server.routes_settings import reader_settings

router = APIRouter(prefix="/api")


class ContextBody(BaseModel):
    level: Literal["section", "book"]
    first_sentence_id: str
    last_sentence_id: str
    regenerate: bool = False
    estimate_id: str | None = None


def _key(unit_id: str, body: ContextBody) -> str:
    return f"context:{unit_id}:{body.level}:{body.first_sentence_id}:{body.last_sentence_id}:{body.regenerate}"


def _prepare(state: AppState, unit_id: str, body: ContextBody):
    require_unit(state, unit_id)
    uc = UnitContext.load(state.db, unit_id)
    try:
        run = service.run_of(uc, body.first_sentence_id, body.last_sentence_id)
    except service.BadRun as exc:
        raise ApiError(422, "invalid_run", "Those sentences are not one run of a paragraph in this unit.") from exc
    return uc, run


def _missing_material(exc: service.BookMaterialMissing) -> ApiError:
    return ApiError(409, "book_material_missing", "Not enough of the book has been read to explain this.",
                    **exc.details)


def _missing_instructions() -> ApiError:
    return ApiError(409, "instructions_missing", "The instructions for this context level have not been written.")


def _failed(err: Exception) -> ApiError:
    if isinstance(err, InvalidOutput):
        return ApiError(502, "model_failed", f"The answer could not be used: {err.errors[0]}.", retryable=True)
    if err.kind == "offline":
        return ApiError(503, "offline", err.message, retryable=True)
    return ApiError(502, "model_failed", err.message, retryable=True)


@router.post("/units/{unit_id}/context/estimate")
def post_context_estimate(unit_id: str, body: ContextBody, state: AppState = Depends(get_state)):
    uc, run = _prepare(state, unit_id, body)
    layer = service.stored(state, body.level, run)
    if layer is not None and not body.regenerate:
        return {"layer": service.layer_payload(state, uc, layer)}
    try:
        req, _ = service.build(state, uc, body.level, run)
    except service.InstructionsMissing as exc:
        raise _missing_instructions() from exc
    except service.BookMaterialMissing as exc:
        raise _missing_material(exc) from exc
    est = service.estimate_request(state, req)
    limit = reader_settings(state)["context.auto_limit_usd"]
    return {"estimate_id": estimates(state).add(_key(unit_id, body), est), **est,
            "auto": bool(limit) and est["est_usd_high"] <= limit}


@router.post("/units/{unit_id}/context")
async def post_context(unit_id: str, body: ContextBody, state: AppState = Depends(get_state)):
    uc, run = _prepare(state, unit_id, body)
    if not body.regenerate:
        layer = service.stored(state, body.level, run)
        if layer is not None:                    # never paid for twice
            return {"layer": service.layer_payload(state, uc, layer), "cost_usd": 0.0}
    check = estimates(state).check(body.estimate_id, _key(unit_id, body))
    if check == "missing":
        raise ApiError(409, "estimate_required", "Loading this needs a cost estimate first.")
    if check == "expired":
        raise ApiError(409, "estimate_expired", "The estimate is more than 10 minutes old; request a new one.")
    require_model_access(state)
    await ensure_online(state)
    try:
        layer, cost = await service.generate(state, uc, body.level, run, regenerate=body.regenerate)
    except service.InstructionsMissing as exc:
        raise _missing_instructions() from exc
    except service.BookMaterialMissing as exc:
        raise _missing_material(exc) from exc
    except (ModelError, InvalidOutput) as err:
        raise _failed(err) from err
    return {"layer": service.layer_payload(state, uc, layer), "cost_usd": cost}


# --- the contents pre-read ------------------------------------------------------------------------

class SurveyBody(BaseModel):
    estimate_id: str | None = None


def _survey_request(state: AppState, document_id: str):
    if docs_repo.get_document(state.db, document_id) is None:
        raise ApiError(404, "not_found", "No such document.")
    try:
        return service.survey_request(state, document_id)
    except service.InstructionsMissing as exc:
        raise _missing_instructions() from exc


@router.post("/documents/{document_id}/contents-survey/estimate")
def post_survey_estimate(document_id: str, state: AppState = Depends(get_state)):
    est = service.estimate_request(state, _survey_request(state, document_id))
    return {"estimate_id": estimates(state).add(f"survey:{document_id}", est), **est}


@router.post("/documents/{document_id}/contents-survey")
async def post_survey(document_id: str, body: SurveyBody | None = None, state: AppState = Depends(get_state)):
    _survey_request(state, document_id)
    check = estimates(state).check(body.estimate_id if body else None, f"survey:{document_id}")
    if check == "missing":
        raise ApiError(409, "estimate_required", "The contents pre-read needs a cost estimate first.")
    if check == "expired":
        raise ApiError(409, "estimate_expired", "The estimate is more than 10 minutes old; request a new one.")
    require_model_access(state)
    await ensure_online(state)
    try:
        version = await service.survey(state, document_id)
    except (ModelError, InvalidOutput) as err:
        raise _failed(err) from err
    return {"book_map_version": version}
