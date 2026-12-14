"""Rendering check results and annotations, both append-only (specs/003 data-model.md).

``repo/quality.py`` is the unrelated page scoring of spec 002.
"""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, new_id, now_iso


def insert_quality(db: Database, version_id: str, checker_version: str, quality: dict[str, Any]) -> str:
    qid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO rendering_quality (id, rendering_version_id, checker_version, quality, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (qid, version_id, checker_version, dumps(quality), now_iso()))
    return qid


def get_quality(db: Database, version_id: str, checker_version: str | None = None) -> dict[str, Any] | None:
    """The result of one checker version, or the latest result when no version is named."""
    if checker_version is None:
        row = db.one("""SELECT quality FROM rendering_quality WHERE rendering_version_id = ?
                        ORDER BY created_at DESC, id DESC LIMIT 1""", (version_id,))
    else:
        row = db.one("SELECT quality FROM rendering_quality WHERE rendering_version_id = ? AND checker_version = ?",
                     (version_id, checker_version))
    return None if row is None else loads(row["quality"])


def insert_annotations(db: Database, version_id: str, annotations: list[dict[str, Any]],
                       rendered_sentence_ids: list[str]) -> None:
    """``sentence_index`` points into ``rendered_sentence_ids``, as for term occurrences."""
    with db.tx() as conn:
        for a in annotations:
            index = a.get("sentence_index")
            conn.execute(
                """INSERT INTO rendering_annotations (id, rendering_version_id, kind, entry_version_id,
                       source_sentence_id, rendered_sentence_id, r_start, r_end, word, gloss)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (new_id(), version_id, a["kind"], a.get("entry_version_id"), a.get("source_sentence_id"),
                 None if index is None else rendered_sentence_ids[index], a.get("r_start"), a.get("r_end"),
                 a.get("word"), a.get("gloss")))


def annotations(db: Database, version_id: str) -> list[dict[str, Any]]:
    rows = db.all(
        """SELECT a.*, v.entry_id FROM rendering_annotations a
           LEFT JOIN glossary_entry_versions v ON v.id = a.entry_version_id
           WHERE a.rendering_version_id = ? ORDER BY a.id""", (version_id,))
    return [dict(r) for r in rows]


def has_retry(db: Database, version_id: str) -> bool:
    row = db.one("""SELECT 1 FROM rendering_versions WHERE based_on_version_id = ?
                    AND json_extract(request, '$.kind') = 'quality_retry' LIMIT 1""", (version_id,))
    return row is not None
