"""Pass 2: per-chunk rendering with validation and one repair attempt (research R9, R10).

An output is stored as a RenderingVersion only after it validates. On a first failure one repair
request is sent with the validator's errors; on a second failure the chunk is marked ``failed``
with a plain-language reason and nothing is stored (the raw output stays in the call log).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.alignment import ValidationResult, validate_batch
from philreader.render.cache import InvalidOutput, execute
from philreader.render.client import ModelError
from philreader.render.partial_json import parse_partial
from philreader.render.prompts import ChunkRequest, UnitContext, build_chunk_request

Emit = Callable[[dict[str, Any]], None]
PARTIAL_EVERY = 160


@dataclass
class BatchResult:
    ready: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    cost_usd: float = 0.0


def failure_reason(errors: list[str]) -> str:
    first = errors[0] if errors else "unknown problem"
    more = f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""
    return f"The rendering failed the alignment check twice: {first}{more}. Retry to request a new rendering."


def _glossary_for(state, uc: UnitContext, chunk_ids: list[str]) -> list[dict[str, Any]]:
    from philreader.glossary import service as glossary

    texts = [uc.context(c).surrounding_text for c in chunk_ids]
    return glossary.relevant_entries(state.db, uc.unit["document_id"], texts)


def _store(state, uc: UnitContext, cr: ChunkRequest, results: dict[str, ValidationResult], chunk_ids: list[str],
           call_id: str, preread_id: str | None, request_info: dict[str, Any], emit: Emit,
           based_on: str | None = None) -> list[str]:
    stored = []
    by_label = {uc.chunk_label(c): c for c in chunk_ids}
    for label, res in results.items():
        cid = by_label.get(label)
        if cid is None or not res.ok:
            continue
        v = renderings_repo.insert_rendering_version(
            state.db, chunk_id=cid, author="ai", request=request_info, sentences=res.sentences,
            preread_version_id=preread_id, provenance_call_id=call_id, terms=res.terms,
            based_on_version_id=based_on)
        chunks_repo.mark_ready(state.db, cid, v["id"])
        emit({"type": "chunk_status", "chunk_id": cid, "status": "ready", "reason": None})
        emit({"type": "chunk_ready", "chunk_id": cid,
              "shown_version": renderings_repo.version_detail(state.db, v["id"])})
        stored.append(cid)
    return stored


async def render_batch(state, uc: UnitContext, chunk_ids: list[str], preread: dict[str, Any] | None, *,
                       emit: Emit, preset: str | None = None, hint: str | None = None, variant: int | None = None,
                       request_kind: str = "initial", on_first_token: Callable[[], None] | None = None,
                       purpose: str | None = None) -> BatchResult:
    """Render one request's worth of chunks (one chunk, or a batch of short neighbours)."""
    db = state.db
    profile = state.profile()
    model = state.resolver().current()
    result = BatchResult()
    labels = {uc.chunk_label(c): c for c in chunk_ids}

    def fail_all(reason: str, ids: list[str] | None = None) -> None:
        for cid in ids or chunk_ids:
            chunks_repo.set_status(db, cid, "failed", reason)
            emit({"type": "chunk_status", "chunk_id": cid, "status": "failed", "reason": reason})
            result.failed[cid] = reason

    if model is None:
        fail_all("No model has been resolved yet; connect to the internet and try again.")
        return result

    glossary = _glossary_for(state, uc, chunk_ids)
    request_info = {"kind": request_kind}
    for k, v in (("preset", preset), ("hint", hint), ("variant", variant)):
        if v not in (None, ""):
            request_info[k] = v

    async def attempt(cr: ChunkRequest) -> tuple[dict[str, ValidationResult], str, Any]:
        buf: list[str] = []
        seen = {"first": False, "parsed": 0}

        async def on_text(delta: str) -> None:
            if not seen["first"]:
                seen["first"] = True
                for cid in chunk_ids:
                    if cid in result.ready:
                        continue
                    chunks_repo.set_status(db, cid, "streaming")
                    emit({"type": "chunk_status", "chunk_id": cid, "status": "streaming", "reason": None})
                if on_first_token is not None:
                    on_first_token()
            buf.append(delta)
            text = "".join(buf)
            if len(text) - seen["parsed"] < PARTIAL_EVERY:
                return
            seen["parsed"] = len(text)
            obj = parse_partial(text)
            for item in (obj or {}).get("chunks", []) if isinstance(obj, dict) else []:
                if isinstance(item, dict) and item.get("chunk") in labels:
                    texts = [s.get("text", "") for s in item.get("sentences", []) if isinstance(s, dict)]
                    emit({"type": "chunk_partial", "chunk_id": labels[item["chunk"]],
                          "sentences": [t for t in texts if isinstance(t, str)]})

        def validate(data: Any) -> list[str]:
            res, batch_errors = validate_batch(cr.contexts, cr.glossary, data)
            return batch_errors + [e for r in res.values() for e in r.errors]

        try:
            outcome = await execute(db, state.client, cr.request, pricing=state.pricing, on_text=on_text,
                                    validate=validate)
            result.cost_usd += outcome.cost_usd
            res, _ = validate_batch(cr.contexts, cr.glossary, outcome.data)
            return res, outcome.call_id, outcome.data
        except InvalidOutput as inv:
            result.cost_usd += inv.cost_usd
            res, batch_errors = validate_batch(cr.contexts, cr.glossary, inv.data)
            return res, inv.call_id, inv.data

    cr = build_chunk_request(profile, model, uc, chunk_ids, preread, glossary, preset=preset, hint=hint,
                             variant=variant, purpose=purpose)
    preread_id = (preread or {}).get("id")
    try:
        res, call_id, data = await attempt(cr)
        result.ready += _store(state, uc, cr, res, chunk_ids, call_id, preread_id, request_info, emit)
        bad = {lab: r for lab, r in res.items() if not r.ok}
        if bad:
            errors = [e for r in bad.values() for e in r.errors]
            rep = build_chunk_request(profile, model, uc, chunk_ids, preread, glossary, preset=preset, hint=hint,
                                      variant=variant, repair=(data, errors))
            res2, call2, _ = await attempt(rep)
            res2 = {lab: r for lab, r in res2.items() if lab in bad}
            result.ready += _store(state, uc, rep, res2, chunk_ids, call2, preread_id,
                                   {**request_info, "repaired": True}, emit)
            still = [labels[lab] for lab, r in res2.items() if not r.ok]
            for cid in still:
                fail_all(failure_reason(res2[uc.chunk_label(cid)].errors), [cid])
    except ModelError as err:
        fail_all(err.message, [c for c in chunk_ids if c not in result.ready])
    return result


def next_variant(state, chunk_id: str) -> int:
    used = renderings_repo.used_variants(state.db, chunk_id)
    n = 1
    while n in used:
        n += 1
    return n


async def regenerate(state, chunk_id: str, *, emit: Emit, preset: str | None = None, hint: str | None = None,
                     variant: int | None = None, request_kind: str = "regenerate") -> BatchResult:
    """Regenerate one chunk. The shown version stays visible until the new one validates."""
    chunk = chunks_repo.get_chunk(state.db, chunk_id)
    uc = UnitContext.load(state.db, chunk["reading_unit_id"])
    if not preset and not hint and variant is None and request_kind == "regenerate":
        variant = next_variant(state, chunk_id)
    preread = (renderings_repo.latest_preread(state.db, uc.unit["id"], status="ready")
               or renderings_repo.latest_preread(state.db, uc.unit["id"]))
    chunks_repo.set_status(state.db, chunk_id, "pending")
    emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "pending", "reason": None})
    return await render_batch(state, uc, [chunk_id], preread, emit=emit, preset=preset, hint=hint,
                              variant=variant, request_kind=request_kind)
