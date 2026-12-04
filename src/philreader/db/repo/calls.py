"""Model-call log and content-addressed cache rows (data-model ModelCall).

A row is written when a call starts (status ``pending``) and finalized exactly once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from philreader.db.connection import Database, dumps, new_id, now_iso
from philreader.secrets import redact

if TYPE_CHECKING:
    from philreader.render.client import ModelRequest


def start_call(db: Database, req: "ModelRequest", request_hash: str) -> str:
    call_id = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO model_calls (id, request_hash, purpose, model_family, model_resolved,
                   prompt_id, prompt_version, profile_id, profile_version, params, input_hashes,
                   status, started_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (call_id, request_hash, req.purpose, req.model_family, req.model_resolved,
             req.prompt_id, req.prompt_version, req.profile_id, req.profile_version,
             dumps(req.params), dumps(req.input_hashes), now_iso()),
        )
    return call_id


def finish_call(db: Database, call_id: str, *, status: str, response: Any = None,
                stop_reason: str | None = None, usage: dict | None = None,
                est_cost_usd: float = 0.0, model_served: str | None = None,
                error: str | None = None) -> None:
    with db.tx() as conn:
        conn.execute(
            """UPDATE model_calls SET model_served = ?, response = ?, stop_reason = ?, usage = ?,
                   est_cost_usd = ?, status = ?, error = ?, finished_at = ?
               WHERE id = ?""",
            (model_served, None if response is None else dumps(response), stop_reason,
             dumps(usage or {}), float(est_cost_usd), status,
             None if error is None else redact(error), now_iso(), call_id),
        )


def insert_cache_hit(db: Database, req: "ModelRequest", request_hash: str, source: Any) -> str:
    call_id = new_id()
    ts = now_iso()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO model_calls (id, request_hash, purpose, model_family, model_resolved,
                   model_served, prompt_id, prompt_version, profile_id, profile_version, params,
                   input_hashes, response, stop_reason, usage, est_cost_usd, status,
                   cache_of_call_id, started_at, finished_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, '{}', 0, 'cache_hit', ?, ?, ?)""",
            (call_id, request_hash, req.purpose, req.model_family, req.model_resolved,
             source["model_served"], req.prompt_id, req.prompt_version, req.profile_id,
             req.profile_version, dumps(req.params), dumps(req.input_hashes),
             source["stop_reason"], source["id"], ts, ts),
        )
    return call_id


def find_ok(db: Database, request_hash: str):
    return db.one(
        """SELECT * FROM model_calls WHERE request_hash = ? AND status = 'ok' AND response IS NOT NULL
           ORDER BY started_at DESC LIMIT 1""",
        (request_hash,),
    )


def get_call(db: Database, call_id: str):
    return db.one("SELECT * FROM model_calls WHERE id = ?", (call_id,))


def list_calls(db: Database, limit: int = 100):
    return db.all(
        """SELECT id, purpose, model_family, model_resolved, model_served, prompt_id, prompt_version,
                  profile_version, usage, est_cost_usd, status, error, stop_reason, cache_of_call_id,
                  started_at, finished_at
           FROM model_calls ORDER BY started_at DESC, id DESC LIMIT ?""",
        (limit,),
    )


def spent_since(db: Database, since_iso: str) -> float:
    row = db.one("SELECT COALESCE(SUM(est_cost_usd), 0) AS s FROM model_calls WHERE started_at >= ?",
                 (since_iso,))
    return float(row["s"])


def finalize_interrupted(db: Database) -> int:
    """App restart: calls left ``pending`` by a killed process are closed as errors."""
    with db.tx() as conn:
        return conn.execute(
            "UPDATE model_calls SET status = 'error', error = 'interrupted', finished_at = ? WHERE status = 'pending'",
            (now_iso(),)).rowcount
