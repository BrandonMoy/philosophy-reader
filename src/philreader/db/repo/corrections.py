"""Repair runs, corrections, and reader decisions (append-only; spec 002, data-model.md).

A *span* is identified by ``(block_id, orig_start, orig_end)`` in the block's original text, which never
changes. The status of a span is derived from its newest correction and newest decision:

====================== ================== ========= ========= =============
correction             latest decision    status    in force  text used
====================== ================== ========= ========= =============
confident, not held    none               applied   yes       replacement
any                    accept             accepted  yes       replacement / decision text
any                    reject             rejected  no        original
any                    edit               edited    yes       decision text
held for review        none               held      no        original
uncertain              none               uncertain no        original
uncertain              leave              left      no        original
====================== ================== ========= ========= =============

Nothing here updates or deletes a row except finishing a run (status, group_results, finished_at).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from philreader.db.connection import Database, dumps, new_id, now_iso

KINDS = ("misread", "run_together", "split_word", "stray_symbol", "other")
DECISIONS = ("accept", "reject", "edit", "leave")
AUTHORS = ("reader", "ai_suggestion")
MAX_REPLACEMENT = 500
MAX_NOTE = 200


@dataclass
class SpanState:
    block_id: str
    orig_start: int
    orig_end: int
    correction: dict[str, Any] | None
    decision: dict[str, Any] | None
    status: str
    in_force: bool
    text_used: str | None


# --- runs ----------------------------------------------------------------------------------------------------

def insert_run(db: Database, *, document_id: str, pages: list[int], estimate: dict, confirmed_at: str) -> str:
    run_id = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO repair_runs (id, document_id, pages, estimate, confirmed_at, status, group_results,
                   created_at) VALUES (?, ?, ?, ?, ?, 'running', '[]', ?)""",
            (run_id, document_id, dumps(pages), dumps(estimate), confirmed_at, now_iso()))
    return run_id


def finish_run(db: Database, run_id: str, status: str, group_results: list[dict]) -> None:
    with db.tx() as conn:
        conn.execute("UPDATE repair_runs SET status = ?, group_results = ?, finished_at = ? WHERE id = ?",
                     (status, dumps(group_results), now_iso(), run_id))


# --- corrections ---------------------------------------------------------------------------------------------

def insert_correction(db: Database, *, run_id: str, block_id: str, sentence_id: str, orig_start: int,
                      orig_end: int, original: str, replacement: str | None, kind: str, confidence: str,
                      suggestion: str | None = None, note: str | None = None, held_for_review: bool = False,
                      provenance_call_id: str | None = None) -> str:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    if confidence == "confident" and not replacement:
        raise ValueError("a confident correction needs a replacement")
    if confidence == "uncertain" and replacement is not None:
        raise ValueError("an uncertain span has no replacement (use suggestion)")
    if note is not None and len(note) > MAX_NOTE:
        raise ValueError(f"note is limited to {MAX_NOTE} characters")
    row = db.one("SELECT text FROM blocks WHERE id = ?", (block_id,))
    if row is None or row["text"][orig_start:orig_end] != original or orig_end <= orig_start:
        raise ValueError("original does not match the block text at that range")
    cid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO corrections (id, repair_run_id, block_id, sentence_id, orig_start, orig_end, original,
                   replacement, suggestion, kind, confidence, note, held_for_review, provenance_call_id,
                   created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (cid, run_id, block_id, sentence_id, orig_start, orig_end, original, replacement, suggestion, kind,
             confidence, note, int(held_for_review), provenance_call_id, now_iso()))
    return cid


def insert_decision(db: Database, *, block_id: str, orig_start: int, orig_end: int, decision: str,
                    replacement: str | None = None, author: str = "reader",
                    correction_id: str | None = None) -> str:
    if decision not in DECISIONS:
        raise ValueError(f"unknown decision {decision!r}")
    if author not in AUTHORS:
        raise ValueError(f"unknown author {author!r}")
    if decision == "edit" and not replacement:
        raise ValueError("an edit needs a replacement")
    if replacement is not None and len(replacement) > MAX_REPLACEMENT:
        raise ValueError(f"replacement is limited to {MAX_REPLACEMENT} characters")
    did = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO correction_decisions (id, block_id, orig_start, orig_end, correction_id, decision,
                   replacement, author, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (did, block_id, orig_start, orig_end, correction_id, decision, replacement, author, now_iso()))
    return did


# --- derived state -------------------------------------------------------------------------------------------

def _derive(c: dict[str, Any] | None, d: dict[str, Any] | None) -> tuple[str, bool, str | None]:
    if d is not None:
        kind = d["decision"]
        if kind == "reject":
            return "rejected", False, None
        if kind == "leave":
            return "left", False, None
        if kind == "edit":
            return "edited", True, d["replacement"]
        text = d["replacement"] or (c["replacement"] if c else None)       # accept
        if text:
            return "accepted", True, text
        return "uncertain", False, None
    if c is None:
        return "uncertain", False, None
    if c["held_for_review"]:
        return "held", False, None
    if c["confidence"] == "confident" and c["replacement"]:
        return "applied", True, c["replacement"]
    return "uncertain", False, None


def span_states(db: Database, block_id: str) -> list[SpanState]:
    corrections: dict[tuple[int, int], dict[str, Any]] = {}
    for r in db.all("SELECT * FROM corrections WHERE block_id = ? ORDER BY created_at, id", (block_id,)):
        corrections[(r["orig_start"], r["orig_end"])] = dict(r)          # newest wins
    decisions: dict[tuple[int, int], dict[str, Any]] = {}
    for r in db.all("SELECT * FROM correction_decisions WHERE block_id = ? ORDER BY decided_at, id", (block_id,)):
        decisions[(r["orig_start"], r["orig_end"])] = dict(r)
    out = []
    for key in sorted(corrections):
        c, d = corrections[key], decisions.get(key)
        status, in_force, text = _derive(c, d)
        out.append(SpanState(block_id, key[0], key[1], c, d, status, in_force, text))
    return out


def has_decision(db: Database, block_id: str, orig_start: int, orig_end: int) -> bool:
    return db.one("SELECT 1 FROM correction_decisions WHERE block_id = ? AND orig_start = ? AND orig_end = ?",
                  (block_id, orig_start, orig_end)) is not None


def store_proposals(db: Database, run_id: str, proposals: list[dict[str, Any]],
                    provenance_call_id: str | None = None) -> dict[str, int]:
    """Store validated proposals. Proposals for a span the reader already decided are discarded (FR-018), and
    a proposal that would overlap a correction in force is discarded (two corrections never overlap)."""
    result = {"stored": 0, "discarded_decided": 0, "discarded_overlap": 0}
    in_force: dict[str, list[tuple[int, int]]] = {}
    for p in proposals:
        block_id, start, end = p["block_id"], p["orig_start"], p["orig_end"]
        if has_decision(db, block_id, start, end):
            result["discarded_decided"] += 1
            continue
        if block_id not in in_force:
            in_force[block_id] = [(s.orig_start, s.orig_end) for s in span_states(db, block_id) if s.in_force]
        if any(a < end and start < b and (a, b) != (start, end) for a, b in in_force[block_id]):
            result["discarded_overlap"] += 1
            continue
        insert_correction(db, run_id=run_id, provenance_call_id=provenance_call_id, **p)
        result["stored"] += 1
        if p["confidence"] == "confident" and not p.get("held_for_review"):
            in_force[block_id] = [x for x in in_force[block_id] if x != (start, end)] + [(start, end)]
    return result


def get_correction(db: Database, correction_id: str) -> dict[str, Any] | None:
    r = db.one("SELECT * FROM corrections WHERE id = ?", (correction_id,))
    return dict(r) if r else None
