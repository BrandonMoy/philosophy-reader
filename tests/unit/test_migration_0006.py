"""0006_sentence_focus applies on top of a database that already holds 001-003 data (specs/004 T004)."""

import sqlite3

import pytest

from philreader.db import connection
from tests.unit.helpers import seed_minimal


def at_version_5(tmp_path):
    conn = connection.connect(tmp_path / "old.db")
    for number, path in connection._migration_files():
        if number > 5:
            break
        fk_off = path.read_text(encoding="utf-8").startswith("-- migrate: foreign_keys=off")
        if fk_off:
            conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("BEGIN;\n" + path.read_text(encoding="utf-8") + f"\nPRAGMA user_version = {number};\nCOMMIT;")
        if fk_off:
            conn.execute("PRAGMA foreign_keys = ON")
    return connection.Database(conn)


def test_applies_after_0005_and_existing_versions_have_no_role(tmp_path):
    db = at_version_5(tmp_path)
    ids = seed_minimal(db)
    connection.migrate(db.conn)
    row = db.one("SELECT role_in_paragraph FROM rendering_versions WHERE id = ?", (ids["rendering_version_id"],))
    assert row["role_in_paragraph"] is None
    assert db.one("PRAGMA user_version")[0] >= 6
    db.close()


@pytest.mark.parametrize("table", ["rendering_notes", "context_layers", "book_maps"])
def test_new_tables_refuse_update_and_delete(db, table):
    seed_minimal(db)
    assert db.one(f"SELECT COUNT(*) AS n FROM {table}")["n"] == 1
    for sql in (f"UPDATE {table} SET id = id", f"DELETE FROM {table}"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(sql)


def test_migration_numbers_are_contiguous_from_one():
    numbers = [n for n, _ in connection._migration_files()]
    assert numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= 6
