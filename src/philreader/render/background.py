"""Background notes (FR-012, US7): generated on request for rows the pre-read flagged, shown only in
the side panel and labeled "AI-generated background". Generated once, then served from storage."""

from __future__ import annotations

from typing import Any

from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.cache import execute
from philreader.render.client import ModelError, ModelRequest
from philreader.render.prompts import UnitContext, block_a, model_params

LABEL = "AI-generated background"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["text"],
          "properties": {"text": {"type": "string"}}}


class NoBackground(Exception):
    pass


def note_dict(row) -> dict[str, Any]:
    return {"id": row["id"], "topic": row["topic"], "text": row["text"], "label": LABEL,
            "created_at": row["created_at"]}


def flag_for(state, uc: UnitContext, chunk: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    pre = (renderings_repo.latest_preread(state.db, uc.unit["id"], status="ready")
           or renderings_repo.latest_preread(state.db, uc.unit["id"]))
    label = f"p{chunk['block_seq'] + 1}"
    return pre, ((pre or {}).get("background_flags") or {}).get(label)


def build_background_request(state, uc: UnitContext, chunk: dict[str, Any], preread: dict[str, Any],
                             topic: str, model: str) -> ModelRequest:
    profile = state.profile()
    block = uc.block(chunk["block_id"])
    text = (f"<paragraph>\n[{uc.block_tag(block)}] {uc.block_text(block)}\n</paragraph>\n\n"
            f"Background topic flagged by the first reading: {topic}\n\nWrite the background note now.")
    prompt = profile.prompt("background")
    return ModelRequest(
        purpose="background", model_family=profile.model.family if not profile.model.pin else "pinned",
        model_resolved=model, prompt_id="background", prompt_version=prompt.version, profile_id=profile.id,
        profile_version=profile.version,
        params=model_params(profile, profile.model.background_effort, 4000),
        system=profile.system_prompt("background"),
        messages=[{"role": "user", "content": [block_a(uc, preread), {"type": "text", "text": text}]}],
        output_schema=SCHEMA,
        input_hashes={"reading_unit_text": uc.unit["text_sha256"], "block_text": block["text_sha256"],
                      "preread_version": preread.get("id")},
        meta={"kind": "background", "chunks": [uc.chunk_label(chunk["id"])]})


async def get_or_create(state, chunk_id: str) -> dict[str, Any]:
    chunk = chunks_repo.get_chunk(state.db, chunk_id)
    if chunk is None:
        raise KeyError(chunk_id)
    existing = renderings_repo.latest_background(state.db, chunk_id)
    if existing is not None:
        return note_dict(existing)
    uc = UnitContext.load(state.db, chunk["reading_unit_id"])
    preread, flag = flag_for(state, uc, dict(chunk))
    if flag is None:
        raise NoBackground()
    model = state.resolver().current()
    if model is None:
        raise ModelError("offline")
    req = build_background_request(state, uc, uc.chunk(chunk_id), preread, flag["topic"], model)
    out = await execute(state.db, state.client, req, pricing=state.pricing,
                        validate=lambda d: [] if isinstance(d, dict) and isinstance(d.get("text"), str)
                        and d["text"].strip() else ["the background note is empty"])
    nid = renderings_repo.insert_background(state.db, chunk_id=chunk_id, topic=flag["topic"],
                                            text=out.data["text"].strip(), provenance_call_id=out.call_id)
    return note_dict(state.db.one("SELECT * FROM background_notes WHERE id = ?", (nid,)))
