"""The reading view serves effective text, marks, and the original (specs/002-source-repair FR-013, SC-005)."""

import pytest

from philreader.db.repo import corrections as corr
from tests.integration.repair_helpers import CASES, case_responder, import_cases_text, run_repair


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("effective pdfs"))


def unit_rows(client, doc_id):
    unit_id = client.get(f"/api/documents/{doc_id}").json()["units"][0]["id"]
    data = client.get(f"/api/units/{unit_id}").json()
    return unit_id, data


def test_uncorrected_documents_have_no_marks_and_same_text(app_client):
    doc = app_client.post("/api/documents/text", json={"title": "Plain", "text": "A first paragraph. It ends.\n\nAnother."}).json()
    _, data = unit_rows(app_client, doc["document"]["id"])
    assert data["stale_count"] == 0
    for row in data["rows"]:
        assert row["source"]["marks"] == [] and row["source"]["text"] == row["source"]["original_text"]


def test_text_marks_and_original_after_repair(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder("mixed"))
    run_repair(app_client, doc_id)
    _, data = unit_rows(app_client, doc_id)
    row = data["rows"][0]
    src = row["source"]
    assert src["original_text"] == CASES["text"]                        # always recoverable (SC-005)
    assert src["text"].startswith("The will of the people") and "human being" in src["text"]
    assert "wiH" in src["text"]                                         # the second occurrence was not proposed
    marks = src["marks"]
    corrected = [m for m in marks if m["kind"] == "corrected"]
    uncertain = [m for m in marks if m["kind"] == "uncertain"]
    assert [src["text"][m["start"]:m["end"]] for m in corrected] == ["will", "human"]
    assert [m["original"] for m in corrected] == ["wiH", "hurnan"]
    assert all(m["ai_generated"] is True and m["confidence"] == "confident" and m["status"] == "applied" for m in corrected)
    assert [src["text"][m["start"]:m["end"]] for m in uncertain] == ["~~s?tution"]
    assert uncertain[0]["suggestion"] == "substitution" and uncertain[0]["note"]
    # sentence offsets index the effective text and still tile it
    spans = [(s["start"], s["end"]) for s in src["sentences"]]
    assert spans[0][0] == 0 and spans[-1][1] == len(src["text"]) and all(a < b for a, b in spans)


def test_reader_edit_is_not_labeled_ai_generated(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder("mixed"))
    run_repair(app_client, doc_id)
    db = app.state.pr.db
    block = db.one("SELECT b.id FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?", (doc_id,))
    span = next(s for s in corr.span_states(db, block["id"]) if s.correction["original"] == "hurnan")
    corr.insert_decision(db, block_id=block["id"], orig_start=span.orig_start, orig_end=span.orig_end,
                         decision="edit", replacement="humane", correction_id=span.correction["id"], author="reader")
    _, data = unit_rows(app_client, doc_id)
    src = data["rows"][0]["source"]
    edited = next(m for m in src["marks"] if m["original"] == "hurnan")
    assert src["text"][edited["start"]:edited["end"]] == "humane" and edited["status"] == "edited"
    assert edited["ai_generated"] is False


def test_footnote_refs_and_locators_use_effective_offsets(app_client, app, pdfs):
    r = app_client.post("/api/documents/pdf", files={"file": ("d.pdf", pdfs["damaged"].read_bytes(), "application/pdf")})
    doc_id = r.json()["document"]["id"]
    prop = app_client.get(f"/api/documents/{doc_id}/boundaries/proposal").json()
    app_client.put(f"/api/documents/{doc_id}/boundaries", json={"boundaries": [
        {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1} for b in prop["boundaries"]]})
    _, before = unit_rows(app_client, doc_id)
    row = next(r for r in before["rows"] if r["source"]["footnote_refs"])
    ref = row["source"]["footnote_refs"][0]
    db = app.state.pr.db
    block = db.one("SELECT id, text FROM blocks WHERE id = ?", (row["block_id"],))
    sent = db.one("SELECT id FROM source_sentences WHERE block_id = ? ORDER BY seq LIMIT 1", (block["id"],))
    if not row["chunk_id"] or row["split_index"] != 0:
        pytest.skip("marker is not in the first chunk of its block")
    run = corr.insert_run(db, document_id=doc_id, pages=[0], estimate={}, confirmed_at="2026-12-13T00:00:00Z")
    corr.insert_correction(db, run_id=run, block_id=block["id"], sentence_id=sent["id"], orig_start=0, orig_end=2,
                           original=block["text"][:2], replacement="12345", kind="misread", confidence="confident")
    _, after = unit_rows(app_client, doc_id)
    moved = next(r for r in after["rows"] if r["chunk_id"] == row["chunk_id"])
    assert moved["source"]["text"].startswith("12345")
    assert moved["source"]["footnote_refs"][0]["offset"] == ref["offset"] + 3
    assert moved["source"]["original_text"] == row["source"]["original_text"]
    assert moved["stale"] is False                                      # nothing rendered yet
