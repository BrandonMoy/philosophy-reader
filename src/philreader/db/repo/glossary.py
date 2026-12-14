"""Glossary entries (identity) and append-only entry versions."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, new_id, now_iso


def get_entry(db: Database, entry_id: str):
    return db.one("SELECT * FROM glossary_entries WHERE id = ?", (entry_id,))


def find_entry(db: Database, document_id: str, key: str):
    return db.one("SELECT * FROM glossary_entries WHERE document_id = ? AND key = ?", (document_id, key))


def insert_entry(db: Database, document_id: str, key: str) -> str:
    eid = new_id()
    with db.tx() as conn:
        conn.execute("INSERT INTO glossary_entries (id, document_id, key, created_at) VALUES (?, ?, ?, ?)",
                     (eid, document_id, key, now_iso()))
    return eid


def version_dict(row) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["surface_forms"] = loads(d["surface_forms"], [])
    d["confusable_with"] = loads(d["confusable_with"], [])
    return d


def current_version(db: Database, entry_id: str) -> dict[str, Any] | None:
    return version_dict(db.one(
        "SELECT * FROM glossary_entry_versions WHERE entry_id = ? ORDER BY seq DESC LIMIT 1", (entry_id,)))


def versions(db: Database, entry_id: str) -> list[dict[str, Any]]:
    return [version_dict(r) for r in db.all(
        "SELECT * FROM glossary_entry_versions WHERE entry_id = ? ORDER BY seq", (entry_id,))]


def get_version(db: Database, version_id: str) -> dict[str, Any] | None:
    return version_dict(db.one("SELECT * FROM glossary_entry_versions WHERE id = ?", (version_id,)))


def insert_version(db: Database, *, entry_id: str, term: str, surface_forms: list[str], rendered_as: str,
                   gloss: str, origin: str, state: str = "active", source_call_id: str | None = None,
                   kind: str = "term", confusable_with: list[str] | None = None) -> str:
    vid = new_id()
    with db.tx() as conn:
        row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM glossary_entry_versions WHERE entry_id = ?",
                           (entry_id,)).fetchone()
        conn.execute(
            """INSERT INTO glossary_entry_versions (id, entry_id, seq, term, surface_forms, rendered_as, gloss,
                   origin, state, source_call_id, created_at, kind, confusable_with)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (vid, entry_id, int(row["m"]) + 1, term, dumps(surface_forms), rendered_as, gloss, origin, state,
             source_call_id, now_iso(), kind, dumps(confusable_with or [])),
        )
    return vid


def entries_with_current(db: Database, document_id: str) -> list[dict[str, Any]]:
    rows = db.all(
        """SELECT e.id AS entry_id, e.key, v.* FROM glossary_entries e
           JOIN glossary_entry_versions v ON v.entry_id = e.id
           WHERE e.document_id = ? AND v.seq = (SELECT MAX(seq) FROM glossary_entry_versions WHERE entry_id = e.id)
           ORDER BY e.key""",
        (document_id,),
    )
    out = []
    for r in rows:
        d = version_dict(r)
        d["entry_id"] = r["entry_id"]
        d["version_id"] = r["id"]
        out.append(d)
    return out


def occurrence_counts(db: Database, document_id: str) -> dict[str, int]:
    rows = db.all(
        """SELECT t.entry_id, COUNT(*) AS n FROM term_occurrences t
           JOIN chunks c ON c.shown_version_id = t.rendering_version_id
           JOIN glossary_entries e ON e.id = t.entry_id
           WHERE e.document_id = ? GROUP BY t.entry_id""",
        (document_id,),
    )
    return {r["entry_id"]: r["n"] for r in rows}


def occurrences(db: Database, entry_id: str):
    return db.all(
        """SELECT t.*, c.id AS chunk_id FROM term_occurrences t
           JOIN chunks c ON c.shown_version_id = t.rendering_version_id
           WHERE t.entry_id = ? ORDER BY t.rendering_version_id, t.r_start""",
        (entry_id,),
    )
