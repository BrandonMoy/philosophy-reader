"""Re-extraction keeps what already exists (specs/002-source-repair R12, plan risk).

Finding recorded by this test: re-extraction never deletes anything. The earlier extraction, the
reading units built from it, and their chunks and renderings stay in the database and stay readable
until the reader confirms the new boundaries. Block ids are NOT carried across (blocks are rebuilt
when boundaries are confirmed); what carries over is the boundary set (``carried_forward``), and
unchanged rows re-render from the content-addressed cache at no cost. Marker separation for an old
document therefore needs the reader to confirm the carried boundaries once ("Update text structure").
"""

import pytest

from philreader.db.repo import corrections as corrections_repo


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("keep pdfs"))


def upload(client, path):
    r = client.post("/api/documents/pdf", files={"file": (path.name, path.read_bytes(), "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()


def confirm(client, doc_id):
    prop = client.get(f"/api/documents/{doc_id}/boundaries/proposal").json()
    r = client.put(f"/api/documents/{doc_id}/boundaries", json={"boundaries": [
        {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1} for b in prop["boundaries"]]})
    assert r.status_code == 200, r.text
    return r.json()["reading_units"]


def counts(db, doc_id):
    q = lambda sql: db.one(sql, (doc_id,))["n"]
    return {
        "units": q("SELECT COUNT(*) AS n FROM reading_units WHERE document_id = ?"),
        "blocks": q("SELECT COUNT(*) AS n FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?"),
        "chunks": q("""SELECT COUNT(*) AS n FROM chunks c JOIN blocks b ON b.id = c.block_id
                       JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?"""),
        "extractions": q("SELECT COUNT(*) AS n FROM extraction_records WHERE document_id = ?"),
    }


def test_reextract_deletes_nothing_and_old_units_stay_readable(app_client, app, pdfs, monkeypatch):
    from philreader.ingest import pdf_extract

    doc = upload(app_client, pdfs["bookmarks"])["document"]
    old_units = confirm(app_client, doc["id"])
    before = counts(app.state.pr.db, doc["id"])
    real = pdf_extract.extract

    def newer(data):
        ex = real(data)
        ex.extractor_version = "philreader-extract 9.9.9"
        next(b for b in ex.blocks if b["kind"] == "paragraph")["text"] += " Added."
        return ex

    monkeypatch.setattr(pdf_extract, "extract", newer)
    res = app_client.post(f"/api/documents/{doc['id']}/reextract").json()
    assert res["changed"] and res["carried_forward"] == len(old_units)
    after = counts(app.state.pr.db, doc["id"])
    assert all(after[k] >= before[k] for k in before) and after["extractions"] == before["extractions"] + 1
    assert app_client.get(f"/api/units/{old_units[0]['id']}").status_code == 200
    # after confirming the carried boundaries the old rows are still stored
    confirm(app_client, doc["id"])
    final = counts(app.state.pr.db, doc["id"])
    assert final["blocks"] >= before["blocks"] and final["chunks"] >= before["chunks"]


def test_new_extraction_links_footnote_refs_when_units_are_confirmed(app_client, app, pdfs):
    doc = upload(app_client, pdfs["damaged"])["document"]
    confirm(app_client, doc["id"])
    db = app.state.pr.db
    refs = db.all("""SELECT r.*, b.text AS body, n.kind AS note_kind FROM footnote_refs r
                     JOIN blocks b ON b.id = r.block_id LEFT JOIN blocks n ON n.id = r.note_block_id
                     JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?""", (doc["id"],))
    assert len(refs) >= 2
    for r in refs:
        assert r["linked"] == 1 and r["note_kind"] == "note" and r["offset"] <= len(r["body"])


def test_identical_reimport_keeps_corrections_and_decisions(app_client, app, pdfs):
    first = upload(app_client, pdfs["damaged"])
    doc_id = first["document"]["id"]
    confirm(app_client, doc_id)
    db = app.state.pr.db
    blk = db.one("""SELECT b.id, s.id AS sid, substr(b.text, 1, 2) AS head FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id
                    JOIN source_sentences s ON s.block_id = b.id
                    WHERE u.document_id = ? AND b.kind = 'paragraph' ORDER BY b.seq, s.seq LIMIT 1""", (doc_id,))
    run = corrections_repo.insert_run(db, document_id=doc_id, pages=[0], estimate={}, confirmed_at="2026-12-13T00:00:00Z")
    cid = corrections_repo.insert_correction(db, run_id=run, block_id=blk["id"], sentence_id=blk["sid"], orig_start=0,
                                             orig_end=2, original=blk["head"], replacement="yy", kind="misread",
                                             confidence="confident")
    corrections_repo.insert_decision(db, block_id=blk["id"], orig_start=0, orig_end=2, decision="reject", correction_id=cid)
    again = app_client.post(
        "/api/documents/pdf", files={"file": ("x.pdf", pdfs["damaged"].read_bytes(), "application/pdf")}).json()
    assert again["existing"] is True and again["document"]["id"] == doc_id
    span = next(s for s in corrections_repo.span_states(db, blk["id"]) if s.orig_start == 0)
    assert span.status == "rejected"
