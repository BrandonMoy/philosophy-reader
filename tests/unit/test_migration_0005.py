"""0005_rendering_quality applies on top of a database that already holds 001 and 002 data."""

import sqlite3

import pytest

from philreader.db import connection
from philreader.db.connection import new_id, now_iso
from tests.unit.helpers import seed_minimal


def at_version_4(tmp_path):
    conn = connection.connect(tmp_path / "old.db")
    for number, path in connection._migration_files():
        if number > 4:
            break
        fk_off = path.read_text(encoding="utf-8").startswith("-- migrate: foreign_keys=off")
        if fk_off:
            conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("BEGIN;\n" + path.read_text(encoding="utf-8") + f"\nPRAGMA user_version = {number};\nCOMMIT;")
        if fk_off:
            conn.execute("PRAGMA foreign_keys = ON")
    return connection.Database(conn)


def test_applies_after_0004_and_existing_rows_get_defaults(tmp_path):
    db = at_version_4(tmp_path)
    ids = seed_minimal(db)
    connection.migrate(db.conn)
    entry = db.one("SELECT kind, confusable_with FROM glossary_entry_versions WHERE id = ?", (ids["entry_version_id"],))
    assert (entry["kind"], entry["confusable_with"]) == ("term", "[]")
    assert db.one("SELECT italics FROM extracted_blocks WHERE id = ?", (ids["xblock_id"],))["italics"] == "[]"
    assert db.one("PRAGMA user_version")[0] >= 5
    db.close()


@pytest.mark.parametrize("table", ["rendering_annotations", "rendering_quality"])
def test_new_tables_refuse_update_and_delete(db, table):
    ids = seed_minimal(db)
    if table == "rendering_annotations":
        db.execute("INSERT INTO rendering_annotations (id, rendering_version_id, kind, word) VALUES (?, ?, "
                   "'not_foreign', 'bei')", (new_id(), ids["rendering_version_id"]))
    else:
        db.execute("INSERT INTO rendering_quality (id, rendering_version_id, checker_version, quality, created_at) "
                   "VALUES (?, ?, '1', '{}', ?)", (new_id(), ids["rendering_version_id"], now_iso()))
    for sql in (f"UPDATE {table} SET rendering_version_id = rendering_version_id", f"DELETE FROM {table}"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute(sql)


def test_one_quality_row_per_version_and_checker(db):
    ids = seed_minimal(db)
    sql = ("INSERT INTO rendering_quality (id, rendering_version_id, checker_version, quality, created_at) "
           "VALUES (?, ?, ?, '{}', 'now')")
    db.execute(sql, (new_id(), ids["rendering_version_id"], "1"))
    db.execute(sql, (new_id(), ids["rendering_version_id"], "2"))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(sql, (new_id(), ids["rendering_version_id"], "1"))


def test_migration_numbers_are_contiguous_from_one():
    numbers = [n for n, _ in connection._migration_files()]
    assert numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= 5
