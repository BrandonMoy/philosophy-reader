"""Text-quality reports (append-only; spec 002 data-model QualityReport)."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, new_id, now_iso

VERDICTS = ("clean", "damaged", "unusable")


def insert_report(db: Database, *, document_id: str, extraction_id: str, scorer_version: str, verdict: str,
                  pages: list[dict[str, Any]], worst_pages: list[int], structure: dict[str, Any]) -> str:
    if verdict not in VERDICTS:
        raise ValueError(f"unknown verdict {verdict!r}")
    rid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO quality_reports (id, document_id, extraction_id, scorer_version, verdict, pages,
                   worst_pages, structure, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (rid, document_id, extraction_id, scorer_version, verdict, dumps(pages), dumps(worst_pages),
             dumps(structure), now_iso()))
    return rid


def latest_report(db: Database, document_id: str) -> dict[str, Any] | None:
    row = db.one("SELECT * FROM quality_reports WHERE document_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
                 (document_id,))
    if row is None:
        return None
    return {**dict(row), "pages": loads(row["pages"], []), "worst_pages": loads(row["worst_pages"], []),
            "structure": loads(row["structure"], {})}
