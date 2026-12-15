"""Interpretive notes on a rendering version, anchored to source sentences (specs/004 data-model.md).

Offsets are block offsets in the original text, like term occurrences. Rows are append-only; a note copied to a
later version keeps the call that wrote it.
"""

from __future__ import annotations

from typing import Any

from philreader.context import references
from philreader.db.connection import Database, new_id


def _with_target(db: Database, version_id: str, note: dict[str, Any]) -> dict[str, Any]:
    """Cross-reference hints that can be resolved now are stored resolved; the rest are tried again on reading."""
    if note.get("ref_unit_id") or not note.get("ref_hint"):
        return note
    own = db.one("""SELECT b.reading_unit_id FROM rendering_versions v JOIN chunks c ON c.id = v.chunk_id
                    JOIN blocks b ON b.id = c.block_id WHERE v.id = ?""", (version_id,))
    target = None if own is None else references.resolve(db, own["reading_unit_id"], note["ref_hint"])
    return note if target is None else {**note, "ref_unit_id": target[0], "ref_segment_id": target[1]}


def insert_notes(db: Database, version_id: str, notes: list[dict[str, Any]]) -> None:
    notes = [_with_target(db, version_id, n) for n in notes]
    with db.tx() as conn:
        for n in notes:
            conn.execute(
                """INSERT INTO rendering_notes (id, rendering_version_id, kind, source_sentence_id, char_start,
                       char_end, text, disputed, ref_hint, ref_unit_id, ref_segment_id, provenance_call_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (new_id(), version_id, n["kind"], n["source_sentence_id"], n["char_start"], n["char_end"],
                 n["text"], int(bool(n.get("disputed"))), n.get("ref_hint"), n.get("ref_unit_id"),
                 n.get("ref_segment_id"), n["provenance_call_id"]))


def notes_for_version(db: Database, version_id: str) -> list[dict[str, Any]]:
    rows = db.all(
        """SELECT n.* FROM rendering_notes n JOIN source_sentences s ON s.id = n.source_sentence_id
           WHERE n.rendering_version_id = ? ORDER BY s.seq, n.char_start, n.id""", (version_id,))
    return [{**dict(r), "disputed": bool(r["disputed"])} for r in rows]
