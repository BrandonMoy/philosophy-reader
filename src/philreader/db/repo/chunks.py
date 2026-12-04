"""Chunks: immutable structure plus the shown-version pointer and status."""

from __future__ import annotations

from philreader.db.connection import Database, new_id

STATUSES = ("none", "pending", "streaming", "ready", "failed")


def insert_chunk(db: Database, *, block_id: str, seq: int, first_sentence_seq: int,
                 last_sentence_seq: int, part_of_split: bool, text_sha256: str) -> str:
    cid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO chunks (id, block_id, seq, first_sentence_seq, last_sentence_seq, part_of_split,
                   text_sha256) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (cid, block_id, seq, first_sentence_seq, last_sentence_seq, int(part_of_split), text_sha256),
        )
    return cid


def get_chunk(db: Database, chunk_id: str):
    return db.one(
        """SELECT c.*, b.reading_unit_id, b.seq AS block_seq, b.kind AS block_kind, b.text AS block_text
           FROM chunks c JOIN blocks b ON b.id = c.block_id WHERE c.id = ?""",
        (chunk_id,),
    )


def chunks_for_unit(db: Database, unit_id: str):
    return db.all(
        """SELECT c.*, b.seq AS block_seq, b.kind AS block_kind, b.text AS block_text,
                  b.reading_unit_id
           FROM chunks c JOIN blocks b ON b.id = c.block_id
           WHERE b.reading_unit_id = ? ORDER BY b.seq, c.seq""",
        (unit_id,),
    )


def chunks_for_block(db: Database, block_id: str):
    return db.all("SELECT * FROM chunks WHERE block_id = ? ORDER BY seq", (block_id,))


def set_status(db: Database, chunk_id: str, status: str, reason: str | None = None) -> None:
    assert status in STATUSES
    with db.tx() as conn:
        conn.execute("UPDATE chunks SET status = ?, failure_reason = ? WHERE id = ?", (status, reason, chunk_id))


def set_shown(db: Database, chunk_id: str, version_id: str) -> None:
    with db.tx() as conn:
        conn.execute("UPDATE chunks SET shown_version_id = ? WHERE id = ?", (version_id, chunk_id))


def mark_ready(db: Database, chunk_id: str, version_id: str) -> None:
    with db.tx() as conn:
        conn.execute(
            "UPDATE chunks SET shown_version_id = ?, status = 'ready', failure_reason = NULL WHERE id = ?",
            (version_id, chunk_id),
        )


def reset_inflight(db: Database) -> list[str]:
    """App restart: chunks left ``pending``/``streaming`` go back to ``pending`` (offered for resume)."""
    with db.tx() as conn:
        rows = conn.execute("SELECT id FROM chunks WHERE status IN ('pending', 'streaming')").fetchall()
        conn.execute("UPDATE chunks SET status = 'pending', failure_reason = NULL WHERE status IN ('pending', 'streaming')")
    return [r["id"] for r in rows]
