"""Quality records and annotations (specs/003 T007)."""

import sqlite3

import pytest

from philreader.db.repo import documents as docs_repo
from philreader.db.repo import quality_checks as repo
from tests.unit.helpers import seed_minimal


def test_insert_and_read(db):
    ids = seed_minimal(db)
    vid = ids["rendering_version_id"]
    repo.insert_quality(db, vid, "1", {"flags": ["too_close"], "overlap": 0.9})
    repo.insert_annotations(db, vid, [
        {"kind": "gloss", "source_sentence_id": ids["sentence_id"], "sentence_index": 0, "r_start": 0, "r_end": 3,
         "word": "One", "gloss": "the first"},
        {"kind": "not_foreign", "word": "bei"}], [ids["rsent_id"]])
    assert repo.get_quality(db, vid, "1")["flags"] == ["too_close"]
    assert repo.get_quality(db, vid, "2") is None
    got = repo.annotations(db, vid)[1:]  # the seed holds one annotation already
    assert [a["kind"] for a in got] == ["gloss", "not_foreign"]
    assert got[0]["rendered_sentence_id"] == ids["rsent_id"] and got[1]["rendered_sentence_id"] is None
    with pytest.raises(sqlite3.IntegrityError):
        repo.insert_quality(db, vid, "1", {"flags": []})


def test_delete_document_removes_both_and_keeps_model_calls(db):
    ids = seed_minimal(db)
    repo.insert_quality(db, ids["rendering_version_id"], "1", {"flags": []})
    repo.insert_annotations(db, ids["rendering_version_id"],
                            [{"kind": "ordinary_sense", "entry_version_id": ids["entry_version_id"]}], [])
    counts = docs_repo.delete_document(db, ids["document_id"])
    assert counts["rendering_quality"] == 2 and counts["rendering_annotations"] == 2
    assert db.one("SELECT COUNT(*) AS n FROM model_calls")["n"] == 1
