"""PDF import, boundary confirmation, and page endpoints (US3, FR-001-003)."""

import pytest

from philreader.config import long_path
from philreader.db.connection import sha256_bytes


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("pdfs"))


def upload(client, path):
    return client.post("/api/documents/pdf", files={"file": (path.name, path.read_bytes(), "application/pdf")})


def test_import_retains_original_and_proposes(app_client, pdfs, config):
    r = upload(app_client, pdfs["bookmarks"])
    assert r.status_code == 201, r.text
    doc = r.json()["document"]
    data = pdfs["bookmarks"].read_bytes()
    assert doc["kind"] == "pdf" and doc["original_sha256"] == sha256_bytes(data)
    stored = long_path(config.originals_dir / f"{doc['original_sha256']}.pdf")
    assert stored.read_bytes() == data
    detail = app_client.get(f"/api/documents/{doc['id']}").json()
    assert detail["boundary_status"] == "proposed"
    assert detail["page_numbering"] == "labels"
    prop = app_client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
    assert prop["source"] == "bookmarks" and prop["inferred"] is False
    assert [b["title"] for b in prop["boundaries"]] == ["Kant: Introduction", "Hegel: Logic, Chapter I",
                                                       "Nietzsche: Prejudices of Philosophers"]
    assert prop["boundaries"][0]["page_index"] == 2


def test_identical_reimport_opens_existing(app_client, pdfs):
    a = upload(app_client, pdfs["bookmarks"]).json()
    b = upload(app_client, pdfs["bookmarks"])
    assert b.status_code in (200, 201)
    assert b.json()["document"]["id"] == a["document"]["id"]
    assert b.json()["existing"] is True
    assert len(app_client.get("/api/documents").json()) == 1


def test_no_text_layer_rejected_without_rows(app_client, pdfs):
    r = upload(app_client, pdfs["scan"])
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "no_text_layer"
    assert "no extractable text" in r.json()["error"]["message"]
    assert app_client.get("/api/documents").json() == []


def test_not_a_pdf_rejected(app_client):
    r = app_client.post("/api/documents/pdf", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert r.status_code == 422


def test_confirm_boundaries_creates_units_exactly(app_client, pdfs):
    doc = upload(app_client, pdfs["bookmarks"]).json()["document"]
    prop = app_client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
    b = prop["boundaries"]
    blocks_p5 = app_client.get(f"/api/documents/{doc['id']}/pages/5/blocks").json()
    assert blocks_p5 and {"block_id", "seq", "kind", "y", "preview"} <= set(blocks_p5[0])
    moved = {"block_start_id": b[1]["block_start_id"], "title": "Hegel", "level": 1}
    added = {"block_start_id": blocks_p5[0]["block_id"], "title": "Kant, later part", "level": 1}
    body = {"boundaries": [{"block_start_id": b[0]["block_start_id"], "title": "Kant", "level": 1}, added, moved]}
    r = app_client.put(f"/api/documents/{doc['id']}/boundaries", json=body)
    assert r.status_code == 200, r.text
    units = r.json()["reading_units"]
    assert [u["title"] for u in units] == ["Kant", "Kant, later part", "Hegel"]
    assert app_client.get(f"/api/documents/{doc['id']}").json()["boundary_status"] == "confirmed"
    unit = app_client.get(f"/api/units/{units[1]['id']}").json()
    assert unit["rows"] and unit["unit"]["page_numbering"] == "labels"


def test_render_before_confirmation_409(app_client, pdfs):
    doc = upload(app_client, pdfs["bookmarks"]).json()["document"]
    # No units exist yet, so render a confirmed unit, then re-propose: a newer confirmed set supersedes it.
    prop = app_client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
    r = app_client.put(f"/api/documents/{doc['id']}/boundaries", json={"boundaries": [
        {"block_start_id": x["block_start_id"], "title": x["title"], "level": 1} for x in prop["boundaries"]]})
    old_unit = r.json()["reading_units"][0]["id"]
    app_client.put(f"/api/documents/{doc['id']}/boundaries", json={"boundaries": [
        {"block_start_id": prop["boundaries"][0]["block_start_id"], "title": "All", "level": 1}]})
    r = app_client.post(f"/api/units/{old_unit}/render", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "boundaries_unconfirmed"


def test_unconfirmed_document_has_no_units(app_client, pdfs):
    doc = upload(app_client, pdfs["headings"]).json()["document"]
    detail = app_client.get(f"/api/documents/{doc['id']}").json()
    assert detail["units"] == [] and detail["boundary_status"] == "proposed"
    prop = app_client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
    assert prop["source"] == "headings" and prop["inferred"] is True
    assert detail["page_numbering"] in ("inferred", "file_index")


def test_page_images(app_client, pdfs):
    doc = upload(app_client, pdfs["bookmarks"]).json()["document"]
    r = app_client.get(f"/api/documents/{doc['id']}/pages/2/thumbnail")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
    r2 = app_client.get(f"/api/documents/{doc['id']}/pages/2/image?dpi=100")
    assert r2.status_code == 200 and len(r2.content) > len(r.content)
    assert app_client.get(f"/api/documents/{doc['id']}/pages/99/image").status_code == 404
    assert app_client.get(f"/api/documents/{doc['id']}/pages/2/image?dpi=5000").status_code == 422


# --- Re-extract --------------------------------------------------------------------------------------

def _confirm_proposal(client, doc_id):
    prop = client.get(f"/api/documents/{doc_id}/boundaries/proposal").json()
    r = client.put(f"/api/documents/{doc_id}/boundaries", json={"boundaries": [
        {"block_start_id": x["block_start_id"], "title": x["title"], "level": x.get("level", 1)}
        for x in prop["boundaries"]]})
    assert r.status_code == 200, r.text
    return r.json()["reading_units"]


def test_reextract_unchanged_writes_nothing(app_client, pdfs, app):
    doc = upload(app_client, pdfs["bookmarks"]).json()["document"]
    r = app_client.post(f"/api/documents/{doc['id']}/reextract")
    assert r.status_code == 200, r.text
    assert r.json()["changed"] is False
    n = app.state.pr.db.one("SELECT COUNT(*) AS n FROM extraction_records WHERE document_id = ?", (doc["id"],))["n"]
    assert n == 1


def test_reextract_carries_confirmed_boundaries_forward(app_client, pdfs, monkeypatch):
    from philreader.ingest import pdf_extract

    doc = upload(app_client, pdfs["bookmarks"]).json()["document"]
    old_units = _confirm_proposal(app_client, doc["id"])
    real = pdf_extract.extract

    def changed_extract(data):
        ex = real(data)
        ex.extractor_version = "philreader-extract 9.9.9"
        body = [b for b in ex.blocks if b["kind"] == "paragraph"]
        body[-1]["text"] += " (corrected)"
        return ex

    monkeypatch.setattr(pdf_extract, "extract", changed_extract)
    r = app_client.post(f"/api/documents/{doc['id']}/reextract")
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["changed"] is True and res["extractor_version"] == "philreader-extract 9.9.9"
    assert res["carried_forward"] == len(old_units)

    detail = app_client.get(f"/api/documents/{doc['id']}").json()
    assert detail["boundary_status"] == "proposed"
    assert detail["extractor_version"] == "philreader-extract 9.9.9"
    # The old chapters stay listed and readable until the new boundaries are confirmed.
    assert [u["id"] for u in detail["units"]] == [u["id"] for u in old_units]
    assert app_client.get(f"/api/units/{old_units[0]['id']}").status_code == 200

    prop = app_client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
    assert prop["reextracted"] is True and prop["confirmed"] is None and prop["source"] == "user"
    assert [b["title"] for b in prop["boundaries"]] == [u["title"] for u in old_units]
    assert all(b["page_index"] is not None for b in prop["boundaries"])

    new_units = _confirm_proposal(app_client, doc["id"])
    assert {u["id"] for u in new_units}.isdisjoint(u["id"] for u in old_units)
    detail = app_client.get(f"/api/documents/{doc['id']}").json()
    assert detail["boundary_status"] == "confirmed"
    assert [u["id"] for u in detail["units"]] == [u["id"] for u in new_units]
    assert app_client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()["reextracted"] is False


def test_reextract_rejects_text_and_missing_original(app_client, pdfs, config):
    t = app_client.post("/api/documents/text", json={"title": "T", "text": "Some text."}).json()
    r = app_client.post(f"/api/documents/{t['document']['id']}/reextract")
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_pdf"
    doc = upload(app_client, pdfs["bookmarks"]).json()["document"]
    long_path(config.originals_dir / f"{doc['original_sha256']}.pdf").unlink()
    r = app_client.post(f"/api/documents/{doc['id']}/reextract")
    assert r.status_code == 409 and r.json()["error"]["code"] == "original_missing"
