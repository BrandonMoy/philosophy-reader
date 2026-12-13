"""Whole-document deletion (constitution 1.1.0, Principle IV exception)."""

import pytest

from philreader.config import long_path
from tests.integration.helpers import import_scenario, paid_calls, render_and_wait

SCENARIO = "us1_kant.json"


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("pdfs"))


def test_delete_rendered_document_then_reimport_is_free(app_client):
    doc = import_scenario(app_client, SCENARIO)
    unit_id = doc["reading_unit_id"]
    render_and_wait(app_client, unit_id)
    calls_before = app_client.get("/api/calls?limit=1000").json()
    paid_before = {c["id"] for c in paid_calls(app_client)}
    assert paid_before

    r = app_client.delete(f"/api/documents/{doc['document']['id']}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted"] is True and body["rows"]["documents"] == 1 and body["rows"]["rendering_versions"] > 0
    assert app_client.get("/api/documents").json() == []
    assert app_client.get(f"/api/documents/{doc['document']['id']}").status_code == 404
    assert app_client.get(f"/api/units/{unit_id}").status_code == 404
    # The call log is kept.
    assert len(app_client.get("/api/calls?limit=1000").json()) == len(calls_before)

    again = import_scenario(app_client, SCENARIO)
    assert again["existing"] is False and again["document"]["id"] != doc["document"]["id"]
    unit = render_and_wait(app_client, again["reading_unit_id"])
    assert all(r["status"] == "ready" for r in unit["rows"])
    # Every valid response comes from the cache. (The recording's deliberately invalid first
    # reply is never cached, so the repair flow repeats that one call.)
    new = [c for c in paid_calls(app_client) if c["id"] not in paid_before]
    assert all(c["status"] == "invalid" for c in new), [c["status"] for c in new]


def test_delete_pdf_removes_original_and_page_cache(app_client, pdfs, config):
    r = app_client.post("/api/documents/pdf", files={"file": ("b.pdf", pdfs["bookmarks"].read_bytes(), "application/pdf")})
    doc = r.json()["document"]
    assert app_client.get(f"/api/documents/{doc['id']}/pages/2/thumbnail").status_code == 200
    original = long_path(config.originals_dir / f"{doc['original_sha256']}.pdf")
    cache = long_path(config.pages_dir / doc["id"])
    assert original.exists() and cache.exists()
    assert app_client.delete(f"/api/documents/{doc['id']}").status_code == 200
    assert not original.exists() and not cache.exists()
    # The same file can be imported again from scratch.
    r = app_client.post("/api/documents/pdf", files={"file": ("b.pdf", pdfs["bookmarks"].read_bytes(), "application/pdf")})
    assert r.status_code == 201 and r.json()["existing"] is False and original.exists()


def test_delete_leaves_other_documents(app_client):
    a = app_client.post("/api/documents/text", json={"title": "A", "text": "Alpha paragraph."}).json()
    b = app_client.post("/api/documents/text", json={"title": "B", "text": "Beta paragraph."}).json()
    assert app_client.delete(f"/api/documents/{a['document']['id']}").status_code == 200
    assert [d["id"] for d in app_client.get("/api/documents").json()] == [b["document"]["id"]]
    assert app_client.get(f"/api/units/{b['reading_unit_id']}").status_code == 200


def test_delete_unknown_document_404(app_client):
    assert app_client.delete("/api/documents/nope").status_code == 404
