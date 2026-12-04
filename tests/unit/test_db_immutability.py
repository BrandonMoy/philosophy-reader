"""Principle II/IV: immutable and append-only tables have no UPDATE path."""

import re
import sqlite3
from pathlib import Path

import pytest

from philreader.db import connection as dbc

REPO_DIR = Path(dbc.__file__).parent / "repo"

IMMUTABLE_TABLES = [
    "extraction_records", "extracted_blocks", "pages", "boundary_sets", "reading_units",
    "blocks", "source_sentences", "locators", "rendering_versions", "rendered_sentences",
    "alignments", "glossary_entries", "glossary_entry_versions", "term_occurrences",
    "background_notes", "self_checks",
]

# table -> columns the repository may UPDATE
ALLOWED_UPDATES = {
    "documents": {"title"},
    "chunks": {"shown_version_id", "status", "failure_reason"},
    "render_jobs": {"status", "confirmed_at"},
    "settings": {"value", "updated_at"},
    # One-shot finalization of a row written when the work started (see migration notes).
    "model_calls": {"model_served", "response", "stop_reason", "usage", "est_cost_usd",
                    "status", "error", "finished_at"},
    "preread_versions": {"role_notes", "background_flags", "status", "provenance_call_id"},
}


def test_migrations_apply_with_wal_and_foreign_keys(db):
    assert db.conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert db.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    tables = {r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for t in IMMUTABLE_TABLES + list(ALLOWED_UPDATES) + ["documents", "chunks"]:
        assert t in tables, t
    # Re-applying migrations is a no-op.
    dbc.migrate(db.conn)


def test_helpers():
    a, b = dbc.new_id(), dbc.new_id()
    assert len(a) == 26 and a != b
    assert dbc.now_iso().endswith("Z")
    # NFC: composed and decomposed forms hash the same.
    assert dbc.sha256_nfc("Bewußtsein ä") == dbc.sha256_nfc("Bewußtsein ä")


def _seed(db):
    from tests.unit.helpers import seed_minimal

    return seed_minimal(db)


@pytest.mark.parametrize("table", IMMUTABLE_TABLES)
def test_immutable_tables_reject_update_and_delete(db, table):
    _seed(db)
    row = db.conn.execute(f"SELECT rowid FROM {table} LIMIT 1").fetchone()
    assert row is not None, f"seed did not create a {table} row"
    cols = [r[1] for r in db.conn.execute(f"PRAGMA table_info({table})")]
    col = cols[-1]
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute(f"UPDATE {table} SET {col} = {col} WHERE rowid = ?", (row[0],))
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute(f"DELETE FROM {table} WHERE rowid = ?", (row[0],))


def test_document_only_title_mutable(db):
    ids = _seed(db)
    db.conn.execute("UPDATE documents SET title = 'New' WHERE id = ?", (ids["document_id"],))
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute("UPDATE documents SET kind = 'pdf' WHERE id = ?", (ids["document_id"],))


def test_chunk_only_pointer_and_status_mutable(db):
    ids = _seed(db)
    cid = ids["chunk_id"]
    db.conn.execute("UPDATE chunks SET status = 'pending', failure_reason = NULL WHERE id = ?", (cid,))
    db.conn.execute("UPDATE chunks SET shown_version_id = ? WHERE id = ?", (ids["rendering_version_id"], cid))
    for col in ("first_sentence_seq", "last_sentence_seq", "part_of_split", "text_sha256", "block_id", "seq"):
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.conn.execute(f"UPDATE chunks SET {col} = {col} WHERE id = ?", (cid,))


def test_finalized_model_call_is_immutable(db):
    ids = _seed(db)
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute("UPDATE model_calls SET status = 'error' WHERE id = ?", (ids["call_id"],))


def test_repository_update_statements_are_allowed():
    pattern = re.compile(r"UPDATE\s+(\w+)\s+SET\s+(.+?)\s+WHERE", re.IGNORECASE | re.DOTALL)
    found = 0
    for path in REPO_DIR.glob("*.py"):
        src = path.read_text(encoding="utf-8")
        assert "DELETE FROM" not in src.upper().replace("\n", " "), f"DELETE in {path.name}"
        for table, sets in pattern.findall(src):
            found += 1
            assert table in ALLOWED_UPDATES, f"{path.name} updates {table}"
            cols = {s.split("=")[0].strip() for s in sets.split(",")}
            assert cols <= ALLOWED_UPDATES[table], f"{path.name} updates {table}.{cols}"
    assert found > 0
