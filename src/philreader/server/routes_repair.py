"""Source-repair endpoints (specs/002-source-repair contracts/http-api.md)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from philreader.db.repo import corrections as corrections_repo
from philreader.ingest.quality import ensure_quality_report
from philreader.server.app import AppState, get_state
from philreader.server.routes_documents import require_document

router = APIRouter(prefix="/api")

STATUSES = ("applied", "accepted", "rejected", "edited", "uncertain")


def correction_counts(state: AppState, document_id: str) -> dict[str, int]:
    counts = dict.fromkeys(STATUSES, 0)
    rows = state.db.all(
        """SELECT DISTINCT c.block_id FROM corrections c JOIN blocks b ON b.id = c.block_id
           JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?""", (document_id,))
    for r in rows:
        for span in corrections_repo.span_states(state.db, r["block_id"]):
            if span.status in counts:
                counts[span.status] += 1
    return counts


def quality_payload(state: AppState, document_id: str) -> dict[str, Any] | None:
    report = ensure_quality_report(state.db, document_id)
    if report is None:
        return None
    return {"verdict": report["verdict"], "scorer_version": report["scorer_version"], "pages": report["pages"],
            "worst_pages": report["worst_pages"], "structure": report["structure"],
            "repair": {"available": report["verdict"] == "damaged", "held_pages": held_pages(state, document_id),
                       "corrections": correction_counts(state, document_id)}}


@router.get("/documents/{document_id}/quality")
def get_quality(document_id: str, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    payload = quality_payload(state, document_id)
    if payload is None:
        from philreader.server.app import ApiError

        raise ApiError(404, "not_found", "This document has no extracted text to score.")
    return payload


# --- repair: estimate, run, stream ---------------------------------------------------------------------------

from datetime import UTC, datetime  # noqa: E402

from fastapi import Request  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from philreader.render.events import END  # noqa: E402
from philreader.repair import cost as repair_cost  # noqa: E402
from philreader.repair.run import run_repair  # noqa: E402
from philreader.server.app import ApiError  # noqa: E402
from philreader.server.routes_rendering import ensure_online, estimates, require_model_access  # noqa: E402


class EstimateBody(BaseModel):
    pages: list[int] | None = Field(default=None, max_length=5000)


class RepairBody(BaseModel):
    estimate_id: str | None = None


def stream_key(document_id: str) -> str:
    return f"repair:{document_id}"


@router.post("/documents/{document_id}/repair/estimate")
def post_repair_estimate(document_id: str, body: EstimateBody | None = None, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    try:
        est = repair_cost.repair_estimate(state, document_id, body.pages if body else None)
    except repair_cost.RepairBlocked as exc:
        raise ApiError(409, exc.code, exc.message) from exc
    store = estimates(state)
    est_id = store.add(document_id, est)
    return {"estimate_id": est_id, **est, "expires_at": datetime.fromtimestamp(store.expires_at(est_id), UTC).isoformat()}


@router.post("/documents/{document_id}/repair", status_code=202)
async def post_repair(document_id: str, body: RepairBody | None = None, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    store = estimates(state)
    check = store.check(body.estimate_id if body else None, document_id)
    if check == "missing":
        raise ApiError(409, "estimate_required", "Repair needs a cost estimate first; confirm the estimate.")
    if check == "expired":
        raise ApiError(409, "estimate_expired", "The estimate is more than 10 minutes old; request a new one.")
    est = store.get(body.estimate_id)
    jobs = state.services["jobs"]
    key = stream_key(document_id)
    if jobs.hub.bus(key).active:
        raise ApiError(409, "repair_active", "A repair is already running for this document.")
    if est["groups_total"] - est["groups_cached"] > 0:
        require_model_access(state)
        await ensure_online(state)
    pages = est["pages"]

    async def work(emit):
        await run_repair(state, document_id, pages, est, emit)

    jobs.start_background(key, work)
    return {"job_id": key}


@router.get("/documents/{document_id}/repair/stream")
async def repair_stream(document_id: str, state: AppState = Depends(get_state)):
    require_document(state, document_id)
    bus = state.services["jobs"].hub.bus(stream_key(document_id))
    queue = bus.subscribe()

    async def gen():
        import json

        try:
            while True:
                event = await queue.get()
                if event is END:
                    break
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="application/x-ndjson")


# --- review: list, decide, accept all, release held (US6) ------------------------------------------------------

from typing import Literal  # noqa: E402

from philreader.db.connection import loads  # noqa: E402
from philreader.repair.effective import effective_chunk_hash  # noqa: E402


class DecisionBody(BaseModel):
    decision: Literal["accept", "reject", "edit", "leave"]
    replacement: str | None = Field(default=None, max_length=corrections_repo.MAX_REPLACEMENT)


def span_page(state: AppState, block_id: str, offset: int) -> int:
    """The PDF page (file index) holding a block offset: the block's first page, advanced by its page breaks."""
    x = state.db.one("SELECT eb.page_index, eb.page_breaks FROM blocks b JOIN extracted_blocks eb ON eb.id = b.extracted_block_id "
                     "WHERE b.id = ?", (block_id,))
    if x is None or x["page_index"] is None:
        return 0
    page = x["page_index"]
    for br in loads(x["page_breaks"], []):
        if br["offset"] <= offset:
            page = br["page_index"]
    return page


def page_display(state: AppState, document_id: str, file_index: int) -> str | None:
    r = state.db.one("SELECT printed_label FROM pages WHERE document_id = ? AND file_index = ?", (document_id, file_index))
    return r["printed_label"] if r else None


def document_of_block(state: AppState, block_id: str) -> str:
    return state.db.one("SELECT u.document_id FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id WHERE b.id = ?",
                        (block_id,))["document_id"]


def blocks_with_corrections(state: AppState, document_id: str) -> list[str]:
    return [r["block_id"] for r in state.db.all(
        """SELECT DISTINCT c.block_id FROM corrections c JOIN blocks b ON b.id = c.block_id
           JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?""", (document_id,))]


def stale_chunk_ids(state: AppState, block_ids: set[str]) -> set[str]:
    """Chunks whose shown rendering was made from text that differs from the current effective text (derived)."""
    out = set()
    for bid in block_ids:
        for c in state.db.all("SELECT id, shown_version_id, text_sha256 FROM chunks WHERE block_id = ?", (bid,)):
            if not c["shown_version_id"]:
                continue
            v = state.db.one("SELECT source_text_sha256 FROM rendering_versions WHERE id = ?", (c["shown_version_id"],))
            if effective_chunk_hash(state.db, c["id"]) != (v["source_text_sha256"] or c["text_sha256"]):
                out.add(c["id"])
    return out


def correction_item(state: AppState, document_id: str, span) -> dict[str, Any]:
    c = span.correction
    page = span_page(state, span.block_id, span.orig_start)
    return {"id": c["id"], "block_id": span.block_id, "sentence_id": c["sentence_id"], "orig_start": span.orig_start,
            "orig_end": span.orig_end, "original": c["original"], "replacement": span.text_used or c["replacement"],
            "suggestion": c["suggestion"], "kind": c["kind"], "confidence": c["confidence"], "status": span.status,
            "note": c["note"], "page": {"file_index": page, "display": page_display(state, document_id, page)},
            "ai_generated": not (span.decision is not None and span.decision["decision"] == "edit"
                                 and span.decision["author"] == "reader")}


def spans_for_document(state: AppState, document_id: str):
    for bid in blocks_with_corrections(state, document_id):
        yield from corrections_repo.span_states(state.db, bid)


@router.get("/documents/{document_id}/corrections")
def list_corrections(document_id: str, page: int | None = None, status: str | None = None,
                     state: AppState = Depends(get_state)):
    require_document(state, document_id)
    items = []
    for span in spans_for_document(state, document_id):
        item = correction_item(state, document_id, span)
        if page is not None and item["page"]["file_index"] != page:
            continue
        if status is not None and item["status"] != status:
            continue
        items.append(item)
    items.sort(key=lambda i: (i["page"]["file_index"], i["block_id"], i["orig_start"]))
    return items


@router.post("/corrections/{correction_id}/decision")
def post_decision(correction_id: str, body: DecisionBody, state: AppState = Depends(get_state)):
    c = corrections_repo.get_correction(state.db, correction_id)
    if c is None:
        raise ApiError(404, "not_found", "No such correction.")
    span = next((s for s in corrections_repo.span_states(state.db, c["block_id"])
                 if (s.orig_start, s.orig_end) == (c["orig_start"], c["orig_end"])), None)
    cur = span.correction if span else c
    replacement, author = None, "reader"
    if body.decision == "edit":
        text = (body.replacement or "").strip()
        if not text:
            raise ApiError(422, "replacement_required", "An edit needs the replacement text.")
        if any(ord(ch) < 32 for ch in text) or "<" in text:
            raise ApiError(422, "invalid_replacement", "The replacement must be plain text on one line.")
        replacement = text
    elif body.decision == "accept" and cur["confidence"] == "uncertain":
        replacement = (body.replacement or cur["suggestion"] or "").strip() or None
        if replacement is None:
            raise ApiError(422, "replacement_required", "This span has no suggestion to accept; edit it instead.")
        author = "reader" if body.replacement else "ai_suggestion"
    elif body.decision == "leave" and cur["confidence"] != "uncertain":
        raise ApiError(409, "not_uncertain", "Only an uncertain span can be left as is.")
    before = stale_chunk_ids(state, {c["block_id"]})
    corrections_repo.insert_decision(state.db, block_id=c["block_id"], orig_start=c["orig_start"], orig_end=c["orig_end"],
                                     decision=body.decision, replacement=replacement, author=author,
                                     correction_id=cur["id"])
    after = stale_chunk_ids(state, {c["block_id"]})
    new = next(s for s in corrections_repo.span_states(state.db, c["block_id"])
               if (s.orig_start, s.orig_end) == (c["orig_start"], c["orig_end"]))
    return {"correction": correction_item(state, document_of_block(state, c["block_id"]), new),
            "stale_chunks": sorted(after - before)}


def _bulk(state: AppState, document_id: str, file_index: int, status: str) -> tuple[int, list[str]]:
    require_document(state, document_id)
    todo = [s for s in spans_for_document(state, document_id)
            if s.status == status and span_page(state, s.block_id, s.orig_start) == file_index]
    blocks = {s.block_id for s in todo}
    before = stale_chunk_ids(state, blocks)
    for s in todo:
        corrections_repo.insert_decision(state.db, block_id=s.block_id, orig_start=s.orig_start, orig_end=s.orig_end,
                                         decision="accept", author="reader", correction_id=s.correction["id"])
    return len(todo), sorted(stale_chunk_ids(state, blocks) - before)


@router.post("/documents/{document_id}/pages/{file_index}/corrections/accept-all")
def post_accept_all(document_id: str, file_index: int, state: AppState = Depends(get_state)):
    n, stale = _bulk(state, document_id, file_index, "applied")
    return {"accepted": n, "stale_chunks": stale}


@router.post("/documents/{document_id}/pages/{file_index}/corrections/release-held")
def post_release_held(document_id: str, file_index: int, state: AppState = Depends(get_state)):
    n, stale = _bulk(state, document_id, file_index, "held")
    return {"applied": n, "stale_chunks": stale}


def held_pages(state: AppState, document_id: str) -> list[int]:
    return sorted({span_page(state, s.block_id, s.orig_start) for s in spans_for_document(state, document_id)
                   if s.status == "held"})
