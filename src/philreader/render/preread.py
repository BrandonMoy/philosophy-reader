"""Pass 1: streamed pre-read of a whole reading unit (FR-007, research R9).

The output streams in schema order (outline -> glossary -> blocks). As soon as the outline and
glossary are complete, a PrereadVersion row is written and handed off so chunk rendering can
start before every role note is written (SC-010). Role notes are emitted as they complete.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from philreader.context import book_map
from philreader.db.repo import renderings as renderings_repo
from philreader.render.cache import InvalidOutput, execute
from philreader.render.client import ModelError
from philreader.render.partial_json import parse_partial
from philreader.render.prompts import UnitContext, build_preread_request

Emit = Callable[[dict[str, Any]], None]
PARSE_EVERY = 240  # characters between partial parses


def validate_preread(data: Any) -> list[str]:
    errors = []
    if not isinstance(data, dict):
        return ["the pre-read output is not an object"]
    for key in ("outline", "glossary", "blocks"):
        if not isinstance(data.get(key), list):
            errors.append(f"the pre-read output has no '{key}' list")
    return errors


def _role_notes(uc: UnitContext, blocks: list[Any]) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    valid = {uc.block_tag(b).split()[0] for b in uc.blocks}
    notes, flags = {}, {}
    for item in blocks:
        if not isinstance(item, dict):
            continue
        label = str(item.get("block", "")).split()[0] if item.get("block") else ""
        if label not in valid:
            continue
        if isinstance(item.get("role_note"), str) and item["role_note"].strip():
            notes[label] = item["role_note"].strip()
        topic = item.get("background_topic")
        if isinstance(topic, str) and topic.strip():
            flags[label] = {"topic": topic.strip()}
    return notes, flags


async def run_preread(state, unit_id: str, *, emit: Emit,
                      on_handoff: Callable[[dict[str, Any]], Awaitable[None] | None] | None = None,
                      stats: dict[str, float] | None = None) -> dict[str, Any]:
    from philreader.glossary import service as glossary

    db = state.db
    profile = state.profile()
    uc = UnitContext.load(db, unit_id)
    model = state.resolver().current()
    if model is None:
        raise ModelError("offline", "No model has been resolved yet; connect to the internet and try again.")
    req = build_preread_request(profile, model, uc, user_entries=glossary.user_entries(db, uc.unit["document_id"]))
    block_ids = {f"p{b['seq'] + 1}": b["id"] for b in uc.blocks}
    holder: dict[str, Any] = {"call_id": None, "preread_id": None, "buf": [], "parsed_at": 0, "notes_sent": set()}

    def send_notes(blocks: list[Any], final: bool) -> None:
        complete = blocks if final else blocks[:-1]
        notes, _ = _role_notes(uc, complete)
        for label, text in notes.items():
            if label not in holder["notes_sent"]:
                holder["notes_sent"].add(label)
                emit({"type": "role_note", "block_id": block_ids[label], "text": text})

    async def handoff(outline: list[Any], candidates: list[Any]) -> None:
        holder["preread_id"] = renderings_repo.insert_preread(
            db, reading_unit_id=unit_id, outline=outline, glossary_candidates=candidates,
            provenance_call_id=holder["call_id"], status="streaming")
        changed = glossary.merge_candidates(db, uc.unit["document_id"], candidates, holder["call_id"])
        if changed:
            emit({"type": "glossary_changed", "entry_ids": changed})
        if on_handoff is not None:
            pre = renderings_repo.get_preread(db, holder["preread_id"])
            r = on_handoff(pre)
            if hasattr(r, "__await__"):
                await r

    async def on_text(delta: str) -> None:
        holder["buf"].append(delta)
        text = "".join(holder["buf"])
        if len(text) - holder["parsed_at"] < PARSE_EVERY:
            return
        holder["parsed_at"] = len(text)
        obj = parse_partial(text)
        if not isinstance(obj, dict):
            return
        if holder["preread_id"] is None and "blocks" in obj and isinstance(obj.get("glossary"), list):
            await handoff(obj.get("outline") or [], obj["glossary"])
        if isinstance(obj.get("blocks"), list):
            send_notes(obj["blocks"], final=False)

    def on_start(call_id: str) -> None:
        holder["call_id"] = call_id

    emit({"type": "preread", "status": "streaming", "reason": None})
    try:
        outcome = await execute(db, state.client, req, pricing=state.pricing, on_text=on_text,
                                validate=validate_preread, on_start=on_start)
    except (ModelError, InvalidOutput) as err:
        reason = err.message if isinstance(err, ModelError) else "The pre-read output could not be read."
        if stats is not None and isinstance(err, InvalidOutput):
            stats["spent"] = stats.get("spent", 0.0) + err.cost_usd
        if holder["preread_id"]:
            renderings_repo.finalize_preread(db, holder["preread_id"], status="failed", role_notes={},
                                             background_flags={}, provenance_call_id=holder["call_id"])
        emit({"type": "preread", "status": "failed", "reason": reason})
        raise
    if stats is not None:
        stats["spent"] = stats.get("spent", 0.0) + outcome.cost_usd
    data = outcome.data
    holder["call_id"] = outcome.call_id
    if holder["preread_id"] is None:
        await handoff(data["outline"], data["glossary"])
    notes, flags = _role_notes(uc, data["blocks"])
    renderings_repo.finalize_preread(db, holder["preread_id"], status="ready", role_notes=notes,
                                     background_flags=flags, provenance_call_id=outcome.call_id)
    book_map.refresh(db, uc.unit["document_id"])  # local; no model call
    send_notes(data["blocks"], final=True)
    emit({"type": "preread", "status": "ready", "reason": None})
    return renderings_repo.get_preread(db, holder["preread_id"])
