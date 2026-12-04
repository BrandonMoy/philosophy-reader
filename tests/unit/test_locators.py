"""Page locators at exact offsets (FR-006, US6-3, data-model Locator)."""

import pytest

from philreader.db.connection import loads
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import units as units_repo
from philreader.ingest.pdf_import import confirm_boundaries, import_pdf


@pytest.fixture
def pdfs(tmp_path):
    from tests.fixtures.make_pdfs import plain, with_bookmarks

    return {"bookmarks": with_bookmarks(tmp_path), "plain": plain(tmp_path)}


def confirm_all(db, profile, doc_id):
    prop = loads(docs_repo.latest_boundary_set(db, doc_id)["boundaries"])
    return confirm_boundaries(db, profile, doc_id, prop)


def test_locator_at_block_start_and_at_page_break(db, profile, pdfs, tmp_path):
    res = import_pdf(db, profile, originals_dir=tmp_path / "o", data=pdfs["bookmarks"].read_bytes(), filename="b.pdf")
    unit_ids = confirm_all(db, profile, res.document_id)
    pages = {p["id"]: p for p in docs_repo.pages_for(db, res.document_id)}
    found_break = False
    for uid in unit_ids:
        for block in units_repo.blocks_for_unit(db, uid):
            locs = db.all("SELECT * FROM locators WHERE block_id = ? ORDER BY offset", (block["id"],))
            assert locs and locs[0]["offset"] == 0
            assert all(l["scheme"] == "page" for l in locs)
            for l in locs:
                page = pages[l["page_id"]]
                assert l["display"] == page["printed_label"]
            if len(locs) > 1:
                found_break = True
                l = locs[1]
                assert 0 < l["offset"] < len(block["text"])
                assert pages[l["page_id"]]["file_index"] == pages[locs[0]["page_id"]]["file_index"] + 1
    assert found_break


def test_fallback_display_form(db, profile, pdfs, tmp_path):
    res = import_pdf(db, profile, originals_dir=tmp_path / "o", data=pdfs["plain"].read_bytes(), filename="p.pdf")
    doc = docs_repo.get_document(db, res.document_id)
    assert doc["page_numbering"] == "file_index"
    ext = docs_repo.latest_extraction(db, res.document_id)
    assert "page_numbering_fallback" in loads(ext["warnings"])
    unit_ids = confirm_all(db, profile, res.document_id)
    locs = units_repo.locators_for_unit(db, unit_ids[0])
    assert locs[0]["display"] == "[PDF p. 1]"
    assert any(l["display"] == "[PDF p. 2]" for l in locs)


def test_unit_payload_translates_locators_to_chunk_offsets(app_client, pdfs):
    r = app_client.post("/api/documents/pdf", files={"file": ("b.pdf", pdfs["bookmarks"].read_bytes(), "application/pdf")})
    doc_id = r.json()["document"]["id"]
    prop = app_client.get(f"/api/documents/{doc_id}/boundaries/proposal").json()
    units = app_client.put(f"/api/documents/{doc_id}/boundaries", json={"boundaries": [
        {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1} for b in prop["boundaries"]]}).json()
    unit = app_client.get(f"/api/units/{units['reading_units'][0]['id']}").json()
    assert unit["unit"]["page_numbering"] == "labels"
    rows = unit["rows"]
    assert rows[0]["source"]["locators"][0] == {"offset": 0, "scheme": "page", "display": "1", "file_index": 2}
    breaks = [(r, l) for r in rows for l in r["source"]["locators"] if l["offset"] > 0]
    assert breaks
    row, loc = breaks[0]
    assert 0 < loc["offset"] < len(row["source"]["text"])
    assert all(r["page"]["file_index"] is not None for r in rows)
    # Rows that start mid-page carry the page they start on.
    assert rows[1]["page"]["display"] in ("1", "2")
