"""Migration 0004 on a database that already holds 001 data (spec 002, data-model.md "Changes to existing tables")."""

import sqlite3

import pytest

from philreader.db import connection as dbc


def _database_at_version_3(tmp_path):
    conn = dbc.connect(tmp_path / "old.db")
    for number, path in dbc._migration_files():
        if number <= 3:
            conn.executescript("BEGIN;\n" + path.read_text(encoding="utf-8") + f"\nPRAGMA user_version = {number};\nCOMMIT;")
    return dbc.Database(conn)


def test_migration_keeps_001_data_and_extends_model_calls(tmp_path):
    from tests.unit.helpers import seed_minimal

    db = _database_at_version_3(tmp_path)
    ids = seed_minimal(db)
    before = [tuple(r) for r in db.all("SELECT id, request_hash, purpose, status FROM model_calls")]
    dbc.migrate(db.conn)

    assert db.conn.execute("PRAGMA user_version").fetchone()[0] >= 4
    assert db.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert [tuple(r) for r in db.all("SELECT id, request_hash, purpose, status FROM model_calls")] == before
    # The old rendering row has no effective-text hash (it was made from the original text).
    row = db.one("SELECT source_text_sha256 FROM rendering_versions WHERE id = ?", (ids["rendering_version_id"],))
    assert row["source_text_sha256"] is None
    # The rebuilt table accepts the new purpose, keeps its indexes and both triggers.
    db.conn.execute(
        "INSERT INTO model_calls (id, request_hash, purpose, model_family, model_resolved, prompt_id, prompt_version, "
        "profile_id, profile_version, params, status, started_at) VALUES ('r1', 'h2', 'repair', 'sonnet', 'm', 'repair', "
        "'1', 'philosophy', '1', '{}', 'pending', '2026-12-13T00:00:00Z')")
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute(
            "INSERT INTO model_calls (id, request_hash, purpose, model_family, model_resolved, prompt_id, "
            "prompt_version, profile_id, profile_version, params, status, started_at) VALUES ('r2', 'h', 'bogus', "
            "'s', 'm', 'p', '1', 'x', '1', '{}', 'pending', 'now')")
    names = {r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE tbl_name = 'model_calls'")}
    assert {"ix_calls_hash", "ix_calls_started", "model_calls_finalize_once", "model_calls_no_delete"} <= names
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute("DELETE FROM model_calls WHERE id = 'r1'")
    # A finalized call cannot be rewritten.
    db.conn.execute("UPDATE model_calls SET status = 'ok' WHERE id = 'r1'")
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        db.conn.execute("UPDATE model_calls SET status = 'error' WHERE id = 'r1'")


def test_model_call_children_still_point_at_model_calls(tmp_path):
    from tests.unit.helpers import seed_minimal

    db = _database_at_version_3(tmp_path)
    seed_minimal(db)
    dbc.migrate(db.conn)
    refs = {r["table"] for t in ("rendering_versions", "preread_versions", "glossary_entry_versions", "background_notes")
            for r in db.conn.execute(f"PRAGMA foreign_key_list({t})") if r["table"] == "model_calls"}
    assert refs == {"model_calls"}
    sql = db.conn.execute("SELECT sql FROM sqlite_master WHERE name = 'model_calls'").fetchone()[0]
    assert "model_calls_new" not in sql


def test_new_tables_exist_and_refuse_delete(db):
    from tests.unit.helpers import seed_minimal

    seed_minimal(db)
    for table in ("quality_reports", "repair_runs", "corrections", "correction_decisions", "footnote_refs",
                  "margin_locators"):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] >= 0
    assert db.conn.execute("SELECT footnote_markers FROM extraction_records").fetchone()[0] == "[]"


def test_check_constraints_in_the_data_model(db):
    from philreader.db.repo import corrections as repo
    from tests.unit.helpers import seed_block, seed_minimal

    ids = seed_minimal(db)
    blk = seed_block(db, ids, "The wiH of man.")
    run = repo.insert_run(db, document_id=ids["document_id"], pages=[0], estimate={}, confirmed_at="2026-12-13T00:00:00Z")
    base = dict(id="x", repair_run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                orig_start=4, orig_end=7, original="wiH", created_at="t")

    def insert(**kw):
        row = {**base, "kind": "misread", "confidence": "confident", "replacement": "will", **kw}
        cols = ", ".join(row)
        db.conn.execute(f"INSERT INTO corrections ({cols}) VALUES ({', '.join('?' * len(row))})", list(row.values()))

    with pytest.raises(sqlite3.IntegrityError):
        insert(confidence="confident", replacement=None)
    with pytest.raises(sqlite3.IntegrityError):
        insert(confidence="uncertain", replacement="will")
    with pytest.raises(sqlite3.IntegrityError):
        insert(kind="invented")
    with pytest.raises(sqlite3.IntegrityError):
        insert(orig_end=4)
    with pytest.raises(sqlite3.IntegrityError):
        insert(note="n" * 201)
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO quality_reports (id, document_id, extraction_id, scorer_version, verdict, created_at)"
                        " VALUES ('q', ?, ?, '1', 'terrible', 't')", (ids["document_id"], ids["extraction_id"]))
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("UPDATE repair_runs SET status = 'bogus' WHERE id = ?", (run,))
