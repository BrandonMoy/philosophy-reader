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


def relative_detail(uc: UnitContext, chunk_id: str, detail: dict[str, Any]) -> dict[str, Any]:
    """Term source offsets are stored as block offsets; the reading view works chunk-relative."""
    from philreader.repair.effective import effective_block, localize_terms

    localize_terms(effective_block(uc.db, uc.chunk(chunk_id)["block_id"]), detail["terms"], *uc.chunk_span(chunk_id))
    return detail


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
            based_on_version_id=based_on, source_text_sha256=uc.chunk_text_sha(cid))
        chunks_repo.mark_ready(state.db, cid, v["id"])
        emit({"type": "chunk_status", "chunk_id": cid, "status": "ready", "reason": None})
        emit({"type": "chunk_ready", "chunk_id": cid,
              "shown_version": relative_detail(uc, cid, renderings_repo.version_detail(state.db, v["id"]))})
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


# --- single-sentence regeneration -----------------------------------------------------------------

def validate_sentence_output(sr, output: Any) -> tuple[list[str], dict[str, Any] | None]:
    """Splice the replacement into the version and validate the whole chunk (rules 1-6).

    Returns errors, or the spliced result: ``{sentences, terms}`` ready to store."""
    from philreader.render.alignment import validate_rendering

    label = sr.context.label
    chunks = output.get("chunks") if isinstance(output, dict) else None
    items = [c for c in chunks or [] if isinstance(c, dict) and c.get("chunk") == label]
    if len(items) != 1:
        return [f"{label}: return exactly one chunk entry labelled {label}"], None
    item = items[0]
    new = item.get("sentences")
    if not isinstance(new, list) or not new:
        return [f"{label}: no replacement sentence"], None
    by_label = {s.label: s for s in sr.context.sentences}
    target = sr.version["sentences"][sr.target_index]
    allowed = {s.label for s in sr.context.sentences if s.id in target["covers"]}
    errors, covered = [], set()
    for s in new:
        covers = set(s.get("covers") or []) if isinstance(s, dict) else set()
        extra = covers - allowed
        if extra:
            errors.append(f"{label}: the replacement may only cover {', '.join(sorted(allowed))}, "
                          f"not {', '.join(sorted(extra))}")
        covered |= covers
    missing = allowed - covered
    if missing:
        errors.append(f"{label}: the replacement must cover {', '.join(sorted(missing))}")
    if errors:
        return errors, None
    old = sr.version["sentences"]
    labels_of = {s.id: s.label for s in sr.context.sentences}
    full = [{"id": f"k{i}", "text": s["text"], "covers": [labels_of[c] for c in s["covers"]]}
            for i, s in enumerate(old[:sr.target_index])]
    new_ids = {}
    for j, s in enumerate(new):
        nid = f"n{j}"
        new_ids[str(s.get("id"))] = nid
        full.append({"id": nid, "text": s.get("text"), "covers": list(s.get("covers") or [])})
    full += [{"id": f"k{sr.target_index + 1 + i}", "text": s["text"], "covers": [labels_of[c] for c in s["covers"]]}
             for i, s in enumerate(old[sr.target_index + 1:])]
    terms = []
    for t in item.get("terms") or []:
        if isinstance(t, dict) and str(t.get("rendered_sentence")) in new_ids:
            terms.append({**t, "rendered_sentence": new_ids[str(t["rendered_sentence"])]})
        elif isinstance(t, dict):
            errors.append(f"{label}: term occurrence refers to {t.get('rendered_sentence')}, which is not a "
                          f"replacement sentence")
    if errors:
        return errors, None
    res = validate_rendering(sr.context, sr.glossary, {"chunk": label, "sentences": full, "terms": terms})
    if not res.ok:
        return res.errors, None
    # Authors: replacement sentences are AI; untouched sentences keep theirs.
    n_new = len(new)
    sentences = []
    for i, s in enumerate(res.sentences):
        if sr.target_index <= i < sr.target_index + n_new:
            sentences.append({**s, "author": "ai"})
        else:
            src = old[i] if i < sr.target_index else old[i - n_new + 1]
            sentences.append({**s, "author": src["author"]})
    # Carry untouched sentences' term occurrences (same text, same offsets).
    carried = []
    for t in sr.version["terms"]:
        i = next(k for k, s in enumerate(old) if s["id"] == t["rendered_sentence_id"])
        if i == sr.target_index:
            continue
        new_index = i if i < sr.target_index else i + n_new - 1
        carried.append({"entry_id": t["entry_id"], "entry_version_id": t["entry_version_id"],
                        "sentence_index": new_index, "r_start": t["r_start"], "r_end": t["r_end"],
                        "source_sentence_id": t["source_sentence_id"], "s_start": t["s_start"], "s_end": t["s_end"]})
    return [], {"sentences": sentences, "terms": carried + res.terms}


async def regenerate_sentence(state, chunk_id: str, rendered_sentence_id: str, *, emit: Emit,
                              preset: str | None = None, hint: str | None = None,
                              purpose: str | None = None) -> BatchResult:
    from philreader.render.prompts import build_sentence_request

    db = state.db
    profile = state.profile()
    chunk = chunks_repo.get_chunk(db, chunk_id)
    uc = UnitContext.load(db, chunk["reading_unit_id"])
    result = BatchResult()
    version = renderings_repo.version_detail(db, chunk["shown_version_id"]) if chunk["shown_version_id"] else None
    if version is None or not any(s["id"] == rendered_sentence_id for s in version["sentences"]):
        raise KeyError(rendered_sentence_id)
    model = state.resolver().current()
    preread = (renderings_repo.latest_preread(db, uc.unit["id"], status="ready")
               or renderings_repo.latest_preread(db, uc.unit["id"]))
    glossary = _glossary_for(state, uc, [chunk_id])

    def fail(reason: str) -> BatchResult:
        chunks_repo.set_status(db, chunk_id, "failed", reason)
        emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "failed", "reason": reason})
        result.failed[chunk_id] = reason
        return result

    if model is None:
        return fail("No model has been resolved yet; connect to the internet and try again.")
    chunks_repo.set_status(db, chunk_id, "pending")
    emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "pending", "reason": None})

    async def on_text(delta: str, seen={"first": False}) -> None:  # noqa: B006 - per-call closure state
        if not seen["first"]:
            seen["first"] = True
            chunks_repo.set_status(db, chunk_id, "streaming")
            emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "streaming", "reason": None})

    async def attempt(sr):
        def validate(data):
            return validate_sentence_output(sr, data)[0]
        try:
            out = await execute(db, state.client, sr.request, pricing=state.pricing, on_text=on_text,
                                validate=validate)
            result.cost_usd += out.cost_usd
            return [], validate_sentence_output(sr, out.data)[1], out.call_id, out.data
        except InvalidOutput as inv:
            result.cost_usd += inv.cost_usd
            return inv.errors, None, inv.call_id, inv.data

    request_info = {"kind": "sentence", "sentence_id": rendered_sentence_id}
    for k, v in (("preset", preset), ("hint", hint)):
        if v not in (None, ""):
            request_info[k] = v
    try:
        sr = build_sentence_request(profile, model, uc, chunk_id, preread, glossary, version, rendered_sentence_id,
                                    preset=preset, hint=hint, purpose=purpose)
        errors, spliced, call_id, data = await attempt(sr)
        if errors:
            rep = build_sentence_request(profile, model, uc, chunk_id, preread, glossary, version,
                                         rendered_sentence_id, preset=preset, hint=hint, repair=(data, errors))
            errors, spliced, call_id, _ = await attempt(rep)
            request_info["repaired"] = True
        if errors:
            return fail(failure_reason(errors))
    except ModelError as err:
        return fail(err.message)
    v = renderings_repo.insert_rendering_version(
        db, chunk_id=chunk_id, author="ai", request=request_info, sentences=spliced["sentences"],
        preread_version_id=(preread or {}).get("id"), provenance_call_id=call_id, terms=spliced["terms"],
        based_on_version_id=version["id"], source_text_sha256=uc.chunk_text_sha(chunk_id))
    chunks_repo.mark_ready(db, chunk_id, v["id"])
    emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "ready", "reason": None})
    emit({"type": "chunk_ready", "chunk_id": chunk_id,
          "shown_version": relative_detail(uc, chunk_id, renderings_repo.version_detail(db, v["id"]))})
    result.ready.append(chunk_id)
    return result
