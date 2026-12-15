"""Notes per version, and deletion of everything 004 adds (specs/004 T006)."""

from philreader.db.repo import documents as docs_repo
from philreader.db.repo import notes as repo
from tests.unit.helpers import seed_minimal


def test_insert_and_read(db):
    ids = seed_minimal(db)
    vid = ids["rendering_version_id"]
    repo.insert_notes(db, vid, [
        {"kind": "ambiguity", "source_sentence_id": ids["sentence_id"], "char_start": 0, "char_end": 3,
         "text": "one, or won", "disputed": True, "ref_hint": None, "provenance_call_id": ids["call_id"]}])
    got = repo.notes_for_version(db, vid)[-1]
    assert (got["kind"], got["char_start"], got["char_end"], got["disputed"]) == ("ambiguity", 0, 3, True)
    assert got["provenance_call_id"] == ids["call_id"] and got["ref_unit_id"] is None


def test_delete_document_removes_notes_layers_and_maps_and_keeps_model_calls(db):
    ids = seed_minimal(db)
    counts = docs_repo.delete_document(db, ids["document_id"])
    assert (counts["rendering_notes"], counts["context_layers"], counts["book_maps"]) == (1, 1, 1)
    assert db.one("SELECT COUNT(*) AS n FROM model_calls")["n"] == 1
