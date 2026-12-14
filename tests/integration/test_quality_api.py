"""Quality endpoint: scoring on import and on first open, no model call (FR-001, FR-001a)."""

import pytest

from philreader.db.repo import quality as quality_repo


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("pdfs"))


def upload(client, path):
    r = client.post("/api/documents/pdf", files={"file": (path.name, path.read_bytes(), "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["document"]["id"]


def test_import_stores_a_report_and_clean_document_has_no_repair(app_client, app, pdfs):
    doc_id = upload(app_client, pdfs["bookmarks"])
    assert quality_repo.latest_report(app.state.pr.db, doc_id) is not None
    q = app_client.get(f"/api/documents/{doc_id}/quality").json()
    assert q["verdict"] == "clean" and q["worst_pages"] == [] and q["repair"]["available"] is False
    assert set(q["structure"]) >= {"footnote_markers_found", "linked", "unlinked", "printed_page_paragraphs",
                                   "total_paragraphs"}
    assert q["repair"]["corrections"] == {"applied": 0, "accepted": 0, "rejected": 0, "edited": 0, "uncertain": 0}
    # asking again does not add reports
    app_client.get(f"/api/documents/{doc_id}/quality")
    n = app.state.pr.db.one("SELECT COUNT(*) AS n FROM quality_reports WHERE document_id = ?", (doc_id,))["n"]
    assert n == 1


def test_damaged_document_lists_worst_pages_with_reasons(app_client, pdfs):
    doc_id = upload(app_client, pdfs["damaged"])
    q = app_client.get(f"/api/documents/{doc_id}/quality").json()
    assert q["verdict"] == "damaged" and q["repair"]["available"] is True
    assert q["worst_pages"] and all(isinstance(i, int) for i in q["worst_pages"])
    worst = next(p for p in q["pages"] if p["file_index"] == q["worst_pages"][0])
    assert worst["verdict"] != "clean" and worst["reasons"]


def test_unusable_document_offers_no_repair(app_client, pdfs):
    doc_id = upload(app_client, pdfs["unusable"])
    q = app_client.get(f"/api/documents/{doc_id}/quality").json()
    assert q["verdict"] == "unusable" and q["repair"]["available"] is False


def test_existing_document_is_scored_on_open_without_a_model_call(app_client, app, fake_client, pdfs):
    doc_id = upload(app_client, pdfs["damaged"])
    db = app.state.pr.db
    with db.tx() as conn:
        conn.execute("INSERT INTO deletion_guard (document_id) VALUES (?)", (doc_id,))   # test-only bypass
        conn.execute("DELETE FROM quality_reports WHERE document_id = ?", (doc_id,))   # as if imported earlier
        conn.execute("DELETE FROM deletion_guard")
    fake_client.requests.clear()
    q = app_client.get(f"/api/documents/{doc_id}/quality").json()
    assert q["verdict"] == "damaged"
    assert fake_client.requests == []
    assert db.one("SELECT COUNT(*) AS n FROM model_calls")["n"] == 0
    assert quality_repo.latest_report(db, doc_id) is not None


def test_document_list_carries_quality(app_client, pdfs):
    upload(app_client, pdfs["damaged"])
    docs = app_client.get("/api/documents").json()
    assert [d["quality"] for d in docs] == ["damaged"]


def test_unknown_document_is_404(app_client):
    assert app_client.get("/api/documents/nope/quality").status_code == 404
