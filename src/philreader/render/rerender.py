"""Render the flagged rows of a unit again, on request (specs/003 research R6).

One call per row: the retry-with-feedback request against the stored version, so the identical-request cache
cannot hand back the same failing text. A row is offered once; every version is kept."""

from __future__ import annotations

import asyncio
from typing import Any

from philreader.checks.run import CHECKER_VERSION, Checker, is_stale
from philreader.db.connection import loads
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import settings as settings_repo
from philreader.render.alignment import validate_batch
from philreader.render.cache import InvalidOutput, execute, lookup, request_hash
from philreader.render.chunk_render import _accepted, _check, _glossary_for, _insert, _problems, _publish
from philreader.render.client import ModelError
from philreader.render.cost import (EstimateInputs, THINKING_ALLOWANCE, estimate_cost, price_for, request_chars,
                                    token_ratio)
from philreader.render.prompts import ChunkRequest, UnitContext, build_chunk_request
from philreader.repair.effective import effective_block, localize_terms

ATTEMPTED_KEY = "quality.retry_attempted"   # versions whose bulk retry came back unusable
CONCURRENCY = 4


def eligible(state, uc: UnitContext) -> list[tuple[str, str]]:
    """``(chunk_id, version_id)`` for each flagged row that can be rendered again."""
    db = state.db
    attempted = set(settings_repo.get(db, ATTEMPTED_KEY) or [])
    out = []
    for c in uc.chunks:
        chunk = chunks_repo.get_chunk(db, c["id"])
        vid = chunk["shown_version_id"]
        if chunk["status"] != "ready" or not vid or vid in attempted:
            continue
        quality = quality_repo.get_quality(db, vid, CHECKER_VERSION)
        if not quality or not quality["flags"] or quality.get("retried"):
            continue
        detail = renderings_repo.version_detail(db, vid)
        if detail["author"] == "user" or any(s["author"] == "user" for s in detail["sentences"]):
            continue
        if detail["request"].get("kind") == "quality_retry" or quality_repo.has_retry(db, vid):
            continue
        if is_stale(uc, c["id"], detail["source_text_sha256"]):
            continue
        out.append((c["id"], vid))
    return out


def _prior_output(state, uc: UnitContext, chunk_id: str, detail: dict[str, Any],
                  glossary: list[dict[str, Any]]) -> dict[str, Any]:
    """The stored version in the shape the model returns it, with the labels of the request."""
    entries = sorted(glossary, key=lambda e: (e.get("key") or e["term"].casefold()))
    entry_labels = {e["entry_id"]: f"g{n}" for n, e in enumerate(entries, start=1)}
    source_labels = {s["id"]: s["label"] for s in uc.chunk_sentences(chunk_id)}
    block = effective_block(state.db, uc.chunk(chunk_id)["block_id"])
    start, end = uc.chunk_span(chunk_id)
    source = uc.chunk_text(chunk_id)
    occurrences = [dict(t) for t in detail["terms"]]
    localize_terms(block, occurrences, start, end)
    rendered_ids = {s["id"]: f"r{n}" for n, s in enumerate(detail["sentences"], start=1)}
    text_of = {s["id"]: s["text"] for s in detail["sentences"]}
    terms = [{"entry": entry_labels[t["entry_id"]], "rendered_sentence": rendered_ids[t["rendered_sentence_id"]],
              "rendered": text_of[t["rendered_sentence_id"]][t["r_start"]:t["r_end"]],
              "source_sentence": source_labels[t["source_sentence_id"]],
              "source": source[t["s_start"]:t["s_end"]]}
             for t in occurrences if t["entry_id"] in entry_labels]
    sentences = [{"id": rendered_ids[s["id"]], "text": s["text"], "covers": [source_labels[c] for c in s["covers"]]}
                 for s in detail["sentences"]]
    return {"chunks": [{"chunk": uc.chunk_label(chunk_id), "sentences": sentences, "terms": terms}]}


def _request(state, uc: UnitContext, preread, model: str, chunk_id: str, version_id: str) -> ChunkRequest:
    detail = renderings_repo.version_detail(state.db, version_id)
    quality = quality_repo.get_quality(state.db, version_id, CHECKER_VERSION)
    glossary = _glossary_for(state, uc, [chunk_id])
    info = detail["request"]
    return build_chunk_request(
        state.profile(), model, uc, [chunk_id], preread, glossary, preset=info.get("preset"), hint=info.get("hint"),
        variant=info.get("variant"),
        feedback=(_prior_output(state, uc, chunk_id, detail, glossary), _problems(uc, [(chunk_id, quality)])))


def _preread(state, unit_id: str):
    return (renderings_repo.latest_preread(state.db, unit_id, status="ready")
            or renderings_repo.latest_preread(state.db, unit_id))


def estimate(state, uc: UnitContext) -> dict[str, Any]:
    profile = state.profile()
    model = state.resolver().current() or profile.model.family
    preread = _preread(state, uc.unit["id"])
    rows = eligible(state, uc)
    requests, system_chars, prefix_chars, cached = [], 0, 0, 0
    for chunk_id, version_id in rows:
        req = _request(state, uc, preread, model, chunk_id, version_id).request
        if lookup(state.db, request_hash(req)) is not None:
            cached += 1
            continue
        system_chars = len(req.system)
        prefix_chars = len(req.messages[0]["content"][0]["text"])
        requests.append((request_chars(req) - system_chars - prefix_chars, len(uc.chunk_text(chunk_id))))
    inputs = EstimateInputs(
        system_chars=system_chars, prefix_chars=prefix_chars, preread_system_chars=0, include_preread=False,
        preread_output_tokens=0, requests=requests, chunks_total=len(rows), chunks_cached=cached,
        thinking_allowance=THINKING_ALLOWANCE.get(profile.model.render_effort, 1500), preread_thinking_allowance=0)
    est = estimate_cost(inputs, price_for(state.pricing, model), token_ratio(state.db))
    est.update(model=model, rows=rows)
    return est


def _not_again(state, version_id: str) -> None:
    attempted = settings_repo.get(state.db, ATTEMPTED_KEY) or []
    settings_repo.set(state.db, ATTEMPTED_KEY, [*attempted, version_id])


async def run(state, unit_id: str, rows: list[tuple[str, str]], *, emit, job_id: str | None = None) -> None:
    uc = UnitContext.load(state.db, unit_id)
    preread = _preread(state, unit_id)
    model = state.resolver().current()
    offered = set(eligible(state, uc))
    rows = [tuple(r) for r in rows if tuple(r) in offered]     # the estimate fixes the set; it can only shrink
    done, spent = 0, 0.0

    def progress(status: str = "running") -> None:
        emit({"type": "job", "job_id": job_id, "status": status, "done": done, "total": len(rows),
              "spent_usd": round(spent, 6)})

    async def one(chunk_id: str, version_id: str) -> None:
        nonlocal done, spent
        emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "streaming", "reason": None})
        cr = _request(state, uc, preread, model, chunk_id, version_id)

        def validate(data: Any) -> list[str]:
            res, batch_errors = validate_batch(cr.contexts, cr.glossary, data)
            return batch_errors + [e for r in res.values() for e in r.errors]

        accepted = []
        try:
            try:
                out = await execute(state.db, state.client, cr.request, pricing=state.pricing, validate=validate)
                data, call_id = out.data, out.call_id
                spent += out.cost_usd
            except InvalidOutput as inv:
                data, call_id = inv.data, inv.call_id
                spent += inv.cost_usd
            results, _ = validate_batch(cr.contexts, cr.glossary, data)
            old = renderings_repo.version_detail(state.db, version_id)
            info = {k: v for k, v in old["request"].items() if k in ("preset", "hint", "variant")}
            info["kind"] = "quality_retry"
            accepted = _accepted(uc, results, [chunk_id], call_id, data, info)
            if not accepted:
                _not_again(state, version_id)
        except ModelError as err:
            emit({"type": "job", "job_id": job_id, "status": "running", "done": done, "total": len(rows),
                  "spent_usd": round(spent, 6), "reason": err.message})
        shown = chunks_repo.get_chunk(state.db, chunk_id)["shown_version_id"]
        publish = shown
        for a in accepted:
            retry_id = _insert(state, uc, a, (preread or {}).get("id"), a.request_info, based_on=version_id)
            checker = Checker(state, uc)
            checker.store(retry_id, _check(state, checker, a))
            if shown == version_id:        # the reader has not chosen another version meanwhile
                publish = retry_id
        _publish(state, uc, chunk_id, publish, emit)
        done += 1
        progress()

    progress()
    if rows and model is not None:
        await one(*rows[0])                # alone first, so the chapter prefix is cached once
        sem = asyncio.Semaphore(CONCURRENCY)

        async def bounded(row) -> None:
            async with sem:
                await one(*row)

        await asyncio.gather(*(bounded(r) for r in rows[1:]))
    progress("done")
