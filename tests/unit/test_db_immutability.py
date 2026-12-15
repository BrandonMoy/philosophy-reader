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
    "background_notes", "self_checks", "quality_reports", "corrections", "correction_decisions",
    "footnote_refs", "margin_locators", "rendering_annotations", "rendering_quality",
    "rendering_notes", "context_layers", "book_maps",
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
    # Finalized as the run progresses (like render_jobs); everything else about a run is immutable.
    "repair_runs": {"status", "group_results", "finished_at"},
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
        for table, sets in pattern.findall(src):
            found += 1
            assert table in ALLOWED_UPDATES, f"{path.name} updates {table}"
            cols = {s.split("=")[0].strip() for s in sets.split(",")}
            assert cols <= ALLOWED_UPDATES[table], f"{path.name} updates {table}.{cols}"
    assert found > 0


# --- Whole-document deletion (constitution 1.1.0, Principle IV exception) -------------------------

PACKAGE_DIR = REPO_DIR.parent.parent


def test_delete_appears_only_in_delete_document():
    """The one DELETE path: documents.delete_document. Nothing else in the package deletes rows."""
    import ast

    for path in PACKAGE_DIR.rglob("*.py"):
        src = path.read_text(encoding="utf-8")
        if "DELETE FROM" not in src.upper():
            continue
        assert path.name == "documents.py" and path.parent == REPO_DIR, f"DELETE in {path}"
        tree = ast.parse(src)
        holders = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                   and "DELETE FROM" in ast.get_source_segment(src, n).upper()]
        assert holders == ["delete_document"], holders


def test_delete_document_removes_every_row_and_releases_guard(db):
    from philreader.db.repo import documents as docs_repo

    ids = _seed(db)
    call_rows = db.conn.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0]
    counts = docs_repo.delete_document(db, ids["document_id"])
    assert counts["documents"] == 1
    for table in IMMUTABLE_TABLES + ["documents", "chunks", "render_jobs", "preread_versions", "repair_runs"]:
        assert db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    # The call log survives; the guard is gone, so deletes are refused again.
    assert db.conn.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == call_rows > 0
    assert db.conn.execute("SELECT COUNT(*) FROM deletion_guard").fetchone()[0] == 0
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute("DELETE FROM model_calls")


def test_delete_document_leaves_other_documents(db):
    from philreader.db.repo import documents as docs_repo

    a = _seed(db)
    b = _seed(db)
    docs_repo.delete_document(db, a["document_id"])
    assert db.conn.execute("SELECT id FROM documents").fetchall()[0][0] == b["document_id"]
    for table, key in (("rendering_versions", "rendering_version_id"), ("glossary_entries", "entry_id"),
                       ("pages", "page_id"), ("extracted_blocks", "xblock_id"), ("self_checks", "self_check_id")):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE id = ?", (b[key],)).fetchone()[0] == 1, table


def test_failed_delete_rolls_back_guard(db, monkeypatch):
    from philreader.db.repo import documents as docs_repo

    ids = _seed(db)
    monkeypatch.setattr(docs_repo, "_DELETES", docs_repo._DELETES + [("no_such_table", "1")])
    with pytest.raises(sqlite3.OperationalError):
        docs_repo.delete_document(db, ids["document_id"])
    assert db.conn.execute("SELECT COUNT(*) FROM deletion_guard").fetchone()[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1


def test_repair_run_only_finalization_columns_are_mutable(db):
    ids = _seed(db)
    run_id = db.conn.execute("SELECT id FROM repair_runs LIMIT 1").fetchone()[0]
    db.conn.execute("UPDATE repair_runs SET status = 'done', group_results = '[]', finished_at = 'x' WHERE id = ?", (run_id,))
    for col in ("document_id", "pages", "estimate", "confirmed_at", "created_at"):
        with pytest.raises(sqlite3.DatabaseError, match="immutable"):
            db.conn.execute(f"UPDATE repair_runs SET {col} = {col} WHERE id = ?", (run_id,))
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute("DELETE FROM repair_runs WHERE id = ?", (run_id,))
    assert ids["document_id"]
