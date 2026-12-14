"""The repair job: groups -> model call -> one retry on malformed output -> validate -> store
(research R6, FR-009..FR-012). Confident corrections take effect as their group finishes."""

from __future__ import annotations

import logging
from typing import Any, Callable

from philreader.db.connection import now_iso
from philreader.db.repo import corrections as corr_repo
from philreader.render.cache import InvalidOutput, execute
from philreader.render.client import ModelError
from philreader.repair import cost as repair_cost
from philreader.repair.request import repair_settings
from philreader.repair.validator import KINDS, validate

log = logging.getLogger("philreader.repair")
Emit = Callable[[dict[str, Any]], None]


def schema_errors(data: Any) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("proposals"), list):
        return ["output must be an object with a 'proposals' list"]
    errors = []
    for i, p in enumerate(data["proposals"]):
        if not isinstance(p, dict):
            errors.append(f"proposal {i + 1} is not an object")
            continue
        for key in ("sentence", "original", "kind", "confidence"):
            if not isinstance(p.get(key), str) or not p[key]:
                errors.append(f"proposal {i + 1}: '{key}' is required")
        if p.get("kind") not in KINDS:
            errors.append(f"proposal {i + 1}: unknown kind {p.get('kind')!r}")
        if p.get("confidence") not in ("confident", "uncertain"):
            errors.append(f"proposal {i + 1}: confidence must be 'confident' or 'uncertain'")
        if p.get("confidence") == "confident" and not p.get("replacement"):
            errors.append(f"proposal {i + 1}: a confident proposal needs a replacement")
    return errors[:20]


def _with_feedback(req, errors: list[str]):
    from dataclasses import replace

    note = ("Your previous output could not be accepted. An automatic check found these problems:\n"
            + "\n".join(f"- {e}" for e in errors)
            + "\nReturn the complete output again, fixing every problem.")
    messages = [dict(m) for m in req.messages]
    messages[0] = {**messages[0], "content": [*messages[0]["content"], {"type": "text", "text": note}]}
    return replace(req, messages=messages, meta={**req.meta, "attempt": 2})


async def run_repair(state, document_id: str, pages: list[int], estimate: dict[str, Any], emit: Emit, *,
                     force: bool = False) -> dict[str, Any]:
    from philreader.server.routes_settings import reader_settings

    groups, chosen, ctx = repair_cost.plan(state, document_id, pages, force=force)
    model = estimate.get("model") or repair_cost.repair_model(state)
    reqs = repair_cost.requests_for(state, document_id, groups, model)
    protected = repair_cost.protected_set(state, document_id)
    max_change = float(reader_settings(state).get("repair.max_page_change", 0.15))
    page_words: dict[int, int] = {}
    for b in ctx["blocks"]:
        if b["first_page"] is not None:
            page_words[b["first_page"]] = page_words.get(b["first_page"], 0) + len(b["text"].split())
    run_id = corr_repo.insert_run(state.db, document_id=document_id, pages=chosen, estimate=estimate,
                                  confirmed_at=now_iso())
    results: list[dict[str, Any]] = []
    spent, done = 0.0, 0
    emit({"type": "repair_job", "status": "running", "done": 0, "total": len(groups), "spent_usd": 0})
    for group, req in zip(groups, reqs):
        emit({"type": "repair_group", "group": group.index, "status": "running", "reason": None, "flagged_pages": []})
        entry: dict[str, Any] = {"group": group.index, "status": "done", "flagged_pages": []}
        try:
            outcome = None
            attempt_req = req
            for attempt in (1, 2):
                try:
                    outcome = await execute(state.db, state.client, attempt_req, pricing=state.pricing,
                                            validate=schema_errors)
                    break
                except InvalidOutput as exc:
                    spent += exc.cost_usd
                    if attempt == 2:
                        raise ModelError("invalid_output", "The model's answer for these pages could not be read.") from exc
                    attempt_req = _with_feedback(req, exc.errors)
            spent += outcome.cost_usd
            checked = validate(group.blocks, outcome.data["proposals"], protected=protected,
                               sentence_lookup=group.lookup(), max_page_change=max_change, page_words=page_words)
            stored = corr_repo.store_proposals(state.db, run_id, checked.proposals, provenance_call_id=outcome.call_id)
            entry.update(flagged_pages=sorted(checked.held_pages), counts=checked.counts(), stored=stored,
                         dropped=len(checked.dropped), cached=outcome.cached)
            emit({"type": "repair_group", "group": group.index, "status": "done", "reason": None,
                  "flagged_pages": entry["flagged_pages"]})
            emit({"type": "unit_changed", "unit_id": group.unit_id})
        except ModelError as exc:
            entry.update(status="failed", reason=exc.message)
            emit({"type": "repair_group", "group": group.index, "status": "failed", "reason": exc.message,
                  "flagged_pages": []})
        except Exception as exc:  # noqa: BLE001
            log.exception("repair group failed")
            entry.update(status="failed", reason="Something went wrong with this group.")
            emit({"type": "repair_group", "group": group.index, "status": "failed", "reason": entry["reason"],
                  "flagged_pages": []})
        results.append(entry)
        done += 1
        emit({"type": "repair_job", "status": "running", "done": done, "total": len(groups),
              "spent_usd": round(spent, 6)})
    failed = sum(1 for r in results if r["status"] == "failed")
    status = "failed" if failed == len(results) else ("partial" if failed else "done")
    corr_repo.finish_run(state.db, run_id, status, results)
    emit({"type": "repair_job", "status": "done" if status == "done" else "partial", "done": done,
          "total": len(groups), "spent_usd": round(spent, 6)})
    return {"run_id": run_id, "status": status, "groups": results}
