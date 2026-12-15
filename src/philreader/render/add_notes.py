"""Render again the rows made before notes existed, on request (specs/004 contracts/http-api.md).

A row is offered when its shown version has no paragraph role: rendered before spec 004, not edited by the
reader, and not out of date. The new rendering is a new version; the old one is kept."""

from __future__ import annotations

import asyncio
from typing import Any

from philreader.checks.run import is_stale
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.cache import lookup, request_hash
from philreader.render.chunk_render import _glossary_for, render_batch
from philreader.render.cost import (EstimateInputs, THINKING_ALLOWANCE, estimate_cost, feedback_chars, price_for,
                                    request_chars, token_ratio)
from philreader.render.prompts import UnitContext, build_chunk_request

CONCURRENCY = 4


def eligible(state, uc: UnitContext) -> list[str]:
    out = []
    for c in uc.chunks:
        chunk = chunks_repo.get_chunk(state.db, c["id"])
        if chunk["status"] != "ready" or not chunk["shown_version_id"]:
            continue
        detail = renderings_repo.version_detail(state.db, chunk["shown_version_id"])
        if detail["role_in_paragraph"] is not None:
            continue
        if detail["author"] == "user" or any(s["author"] == "user" for s in detail["sentences"]):
            continue
        if not is_stale(uc, c["id"], detail["source_text_sha256"]):
            out.append(c["id"])
    return out


def _preread(state, unit_id: str):
    return (renderings_repo.latest_preread(state.db, unit_id, status="ready")
            or renderings_repo.latest_preread(state.db, unit_id))


def estimate(state, uc: UnitContext) -> dict[str, Any]:
    profile = state.profile()
    model = state.resolver().current() or profile.model.family
    preread = _preread(state, uc.unit["id"])
    rows = eligible(state, uc)
    requests, system_chars, prefix_chars, cached = [], 0, 0, 0
    for chunk_id in rows:
        req = build_chunk_request(profile, model, uc, [chunk_id], preread,
                                  _glossary_for(state, uc, [chunk_id])).request
        if lookup(state.db, request_hash(req)) is not None:
            cached += 1
            continue
        system_chars = len(req.system)
        prefix_chars = len(req.messages[0]["content"][0]["text"])
        requests.append((request_chars(req) - system_chars - prefix_chars, len(uc.chunk_text(chunk_id))))
    inputs = EstimateInputs(
        system_chars=system_chars, prefix_chars=prefix_chars, preread_system_chars=0, include_preread=False,
        preread_output_tokens=0, requests=requests, chunks_total=len(rows), chunks_cached=cached,
        thinking_allowance=THINKING_ALLOWANCE.get(profile.model.render_effort, 1500), preread_thinking_allowance=0,
        retry_feedback_chars=feedback_chars(profile))
    est = estimate_cost(inputs, price_for(state.pricing, model), token_ratio(state.db))
    est.update(model=model, rows=rows)
    return est


async def run(state, unit_id: str, rows: list[str], *, emit, job_id: str | None = None) -> None:
    uc = UnitContext.load(state.db, unit_id)
    preread = _preread(state, unit_id)
    offered = set(eligible(state, uc))
    rows = [r for r in rows if r in offered]      # the estimate fixes the set; it can only shrink
    done, spent = 0, 0.0

    def progress(status: str = "running") -> None:
        emit({"type": "job", "job_id": job_id, "status": status, "done": done, "total": len(rows),
              "spent_usd": round(spent, 6)})

    async def one(chunk_id: str) -> None:
        nonlocal done, spent
        kept = chunks_repo.get_chunk(state.db, chunk_id)["shown_version_id"]
        chunks_repo.set_status(state.db, chunk_id, "pending")
        emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "pending", "reason": None})
        result = await render_batch(state, uc, [chunk_id], preread, emit=emit, request_kind="add_notes")
        spent += result.cost_usd
        if chunk_id in result.failed:             # the row keeps the rendering it had
            chunks_repo.mark_ready(state.db, chunk_id, kept)
            emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "failed", "regenerate_failed": True,
                  "reason": result.failed[chunk_id]})
        done += 1
        progress()

    progress()
    if rows:
        await one(rows[0])                        # alone first, so the chapter prefix is cached once
        sem = asyncio.Semaphore(CONCURRENCY)

        async def bounded(chunk_id: str) -> None:
            async with sem:
                await one(chunk_id)

        await asyncio.gather(*(bounded(r) for r in rows[1:]))
    progress("done")
