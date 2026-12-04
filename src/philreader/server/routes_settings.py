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
    "overlays": {"terms": True, "hover": True, "background": True, "role_notes": True},
    "view_mode": "paragraph",
    "focus_mode": False,
    "self_check": False,
    "last_position": None,
}


class Overlays(BaseModel):
    terms: bool | None = None
    hover: bool | None = None
    background: bool | None = None
    role_notes: bool | None = None


class SettingsPatch(BaseModel):
    font_size: int | None = Field(default=None, ge=14, le=28)
    theme: Literal["light", "dark"] | None = None
    overlays: Overlays | None = None
    view_mode: Literal["paragraph", "sentence"] | None = None
    focus_mode: bool | None = None
    self_check: bool | None = None
    last_position: dict[str, Any] | None = None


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
    data = patch.model_dump(exclude_unset=True)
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
