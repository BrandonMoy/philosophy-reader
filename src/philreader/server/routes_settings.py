"""Settings, health, and call log endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from philreader.db.connection import loads
from philreader.db.repo import calls as calls_repo
from philreader.db.repo import settings as settings_repo
from philreader.server.app import AppState, get_state

router = APIRouter(prefix="/api")

READER_KEY = "reader"
DEFAULTS: dict[str, Any] = {
    "font_size": 18,
    "theme": "light",
    "overlays": {"terms": True, "hover": True, "background": True, "role_notes": True, "glosses": True,
                 "flags": True},
    # Rendering checks (spec 003)
    "checks_overlap_threshold": settings_repo.DEFAULT_OVERLAP_THRESHOLD,
    "view_mode": "paragraph",
    "focus_mode": False,
    "self_check": False,
    "last_position": None,
    # Source repair (spec 002; data-model.md settings.*)
    "repair.max_page_change": 0.15,
    "view.show_corrections": True,
    "view.show_original": False,
}


class Overlays(BaseModel):
    terms: bool | None = None
    hover: bool | None = None
    background: bool | None = None
    role_notes: bool | None = None
    glosses: bool | None = None
    flags: bool | None = None


class SettingsPatch(BaseModel):
    font_size: int | None = Field(default=None, ge=14, le=28)
    theme: Literal["light", "dark"] | None = None
    overlays: Overlays | None = None
    view_mode: Literal["paragraph", "sentence"] | None = None
    focus_mode: bool | None = None
    self_check: bool | None = None
    checks_overlap_threshold: float | None = Field(default=None, ge=0.20, le=0.95)
    last_position: dict[str, Any] | None = None
    max_page_change: float | None = Field(default=None, ge=0.05, le=0.40, alias="repair.max_page_change")
    show_corrections: bool | None = Field(default=None, alias="view.show_corrections")
    show_original: bool | None = Field(default=None, alias="view.show_original")

    model_config = {"populate_by_name": False}


def reader_settings(state: AppState) -> dict[str, Any]:
    stored = settings_repo.get(state.db, READER_KEY, {}) or {}
    merged = {**DEFAULTS, **stored}
    merged["overlays"] = {**DEFAULTS["overlays"], **(stored.get("overlays") or {})}
    return merged


@router.get("/settings")
def get_settings(state: AppState = Depends(get_state)):
    return reader_settings(state)


@router.patch("/settings")
def patch_settings(patch: SettingsPatch, state: AppState = Depends(get_state)):
    current = reader_settings(state)
    data = patch.model_dump(exclude_unset=True, by_alias=True)
    if "overlays" in data and data["overlays"] is not None:
        current["overlays"].update({k: v for k, v in data.pop("overlays").items() if v is not None})
    for k, v in data.items():
        if v is not None or k == "last_position":
            current[k] = v
    settings_repo.set(state.db, READER_KEY, current)
    return current


@router.get("/health")
def health(state: AppState = Depends(get_state)):
    resolver = state.resolver()
    info = resolver.info()
    return {
        "key_configured": bool(state.key_check()),
        "online": state.online,
        "model": {k: info.get(k) for k in ("family", "resolved", "resolved_at", "previous", "pinned", "changed_at")},
        "profile": {"id": state.profile().id, "version": state.profile().version},
    }


@router.get("/calls")
def list_calls(limit: int = Query(100, ge=1, le=1000), state: AppState = Depends(get_state)):
    out = []
    for r in calls_repo.list_calls(state.db, limit):
        d = dict(r)
        d["usage"] = loads(d["usage"], {})
        d["cache_hit"] = d["status"] == "cache_hit"
        d["served_differs"] = bool(d["model_served"] and d["model_served"] != d["model_resolved"])
        out.append(d)
    return out


# --- optional self-check (SC-007, research R15.5) ---------------------------------------------------

class SelfCheckBody(BaseModel):
    rendering_version_id: str
    before: Literal["yes", "partly", "no"]
    after: Literal["yes", "partly", "no"] | None = None


@router.post("/chunks/{chunk_id}/self-check", status_code=201)
def post_self_check(chunk_id: str, body: SelfCheckBody, state: AppState = Depends(get_state)):
    from philreader.db.repo import renderings as renderings_repo
    from philreader.server.app import ApiError

    version = renderings_repo.get_version_row(state.db, body.rendering_version_id)
    if version is None or version["chunk_id"] != chunk_id:
        raise ApiError(422, "invalid_version", "That version does not belong to this row.")
    sid = renderings_repo.insert_self_check(state.db, chunk_id=chunk_id, rendering_version_id=body.rendering_version_id,
                                            before=body.before, after=body.after)
    return {"id": sid}


@router.get("/self-check/summary")
def self_check_summary(state: AppState = Depends(get_state)):
    from philreader.db.repo import renderings as renderings_repo

    return renderings_repo.self_check_summary(state.db)
