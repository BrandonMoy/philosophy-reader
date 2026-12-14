"""Printed-page locators and marginal pagination (specs/002-source-repair US7, FR-006, FR-007, SC-006)."""

import pytest

from tests.integration.test_pdf_import_api import upload


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("folio pdfs"))


def confirm(client, path):
    doc = upload(client, path).json()["document"]
    prop = client.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
    r = client.put(f"/api/documents/{doc['id']}/boundaries", json={"boundaries": [
        {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1} for b in prop["boundaries"]]})
    assert r.status_code in (200, 201), r.text
    return doc["id"], r.json()["reading_units"]


def all_rows(client, units):
    return [row for u in units for row in client.get(f"/api/units/{u['id']}").json()["rows"]]


def test_paragraphs_show_the_printed_page_even_with_damaged_folios(app_client, pdfs):
    doc_id, units = confirm(app_client, pdfs["folios"])
    assert app_client.get(f"/api/documents/{doc_id}").json()["page_numbering"] == "inferred"
    rows = [r for r in all_rows(app_client, units) if r["block_kind"] == "paragraph"]
    shown = [r for r in rows if r["page"] and not r["page"]["display"].startswith("[PDF")]
    assert rows and len(shown) / len(rows) >= 0.95
    assert rows[0]["page"]["display"] == "134"
    q = app_client.get(f"/api/documents/{doc_id}/quality").json()["structure"]
    assert q["printed_page_paragraphs"] / q["total_paragraphs"] >= 0.95


def test_marginal_pagination_is_a_locator_and_not_body_text(app_client, pdfs):
    doc_id, units = confirm(app_client, pdfs["folios"])
    rows = all_rows(app_client, units)
    found = [m["display"] for r in rows for m in r["source"]["margin_locators"]]
    assert found and all(d.startswith("H. ") for d in found)
    assert not any("H. 5" in r["source"]["text"] for r in rows)
    for r in rows:
        for m in r["source"]["margin_locators"]:
            assert 0 <= m["offset"] <= len(r["source"]["text"])


def test_documents_without_printed_numbers_fall_back_to_labeled_file_pages(app_client, pdfs):
    doc_id, units = confirm(app_client, pdfs["plain"])
    assert app_client.get(f"/api/documents/{doc_id}").json()["page_numbering"] == "file_index"
    rows = all_rows(app_client, units)
    assert rows and all(r["page"]["display"].startswith("[PDF p.") for r in rows if r["page"])
    assert all(r["source"]["margin_locators"] == [] for r in rows)
