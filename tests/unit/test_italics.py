"""Italic phrases recorded per extracted block (specs/003 research R2, T037)."""

import pytest

from philreader.db.connection import Database
from philreader.ingest import pdf_extract
from philreader.ingest.pdf_import import _block_signature


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import italic, make_all

    out = tmp_path_factory.mktemp("italic pdfs ü")
    return {**make_all(out), "italic": italic(out)}


def blocks_of(pdfs, key):
    return pdf_extract.extract(pdfs[key].read_bytes()).blocks


def test_italic_phrases_are_recorded_per_block(pdfs):
    body = [b for b in blocks_of(pdfs, "italic") if b["kind"] == "paragraph"]
    first, second = body
    assert first["italics"] == ["habito", "diligo", "recta ratio", "a priori"]
    assert all(phrase in first["text"] for phrase in first["italics"])
    assert second["italics"] == []


def test_the_extractor_version_is_bumped(pdfs):
    assert "1.4.0" in pdf_extract.extract(pdfs["italic"].read_bytes()).extractor_version


def test_upright_documents_record_none(pdfs):
    for key in ("bookmarks", "spread"):
        assert all(b["italics"] == [] for b in blocks_of(pdfs, key))


def test_a_change_only_in_italics_is_a_change(pdfs):
    new = blocks_of(pdfs, "italic")
    old = [{**b, "italics": []} for b in new]
    assert _block_signature(old) != _block_signature(new)
    assert _block_signature(new) == _block_signature([dict(b) for b in new])


def test_italics_are_stored_and_read_back(pdfs, app_client):
    with pdfs["italic"].open("rb") as f:
        r = app_client.post("/api/documents/pdf", files={"file": ("italic words.pdf", f, "application/pdf")})
    assert r.status_code in (200, 201), r.text
    db: Database = app_client.app.state.pr.db
    stored = [row["italics"] for row in db.all("SELECT italics FROM extracted_blocks ORDER BY seq")]
    assert any("habito" in s for s in stored)


def test_pasted_text_has_none(app_client):
    app_client.post("/api/documents/text", json={"title": "T", "text": "Colo is a verb."})
    db: Database = app_client.app.state.pr.db
    assert {row["italics"] for row in db.all("SELECT italics FROM extracted_blocks")} <= {"[]"}
