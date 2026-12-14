"""Extractor 1.2.0 structure: footnote markers, page markers (specs/002-source-repair FR-003, FR-005, FR-020)."""

import re

import pytest

from philreader.ingest import pdf_extract


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("structure pdfs"))


def test_version_and_markers_are_recorded(pdfs):
    ex = pdf_extract.extract(pdfs["damaged"].read_bytes())
    assert "1.4.0" in ex.extractor_version
    linked = [m for m in ex.footnote_markers if m["linked"]]
    assert len(linked) >= 2
    by_id = {b["id"]: b for b in ex.blocks}
    for m in linked:
        assert m["original"].endswith(m["marker"]) and len(m["original"]) > len(m["marker"])
        block = by_id[m["block_id"]]
        assert by_id[m["note_block_id"]]["kind"] == "note"
        assert m["original"] not in block["text"]


def test_body_text_has_no_page_or_locator_strings(pdfs):
    for key in ("bookmarks", "damaged", "spread"):
        ex = pdf_extract.extract(pdfs[key].read_bytes())
        for b in ex.blocks:
            assert "PDF p." not in b["text"] and "[PDF" not in b["text"], b["text"][:80]


def test_cross_page_paragraph_is_one_block_with_a_page_break(pdfs):
    ex = pdf_extract.extract(pdfs["bookmarks"].read_bytes())
    crossing = [b for b in ex.blocks if b["page_breaks"]]
    assert crossing
    for b in crossing:
        for br in b["page_breaks"]:
            assert 0 < br["offset"] < len(b["text"]) and set(br) >= {"offset", "page_index"}


def test_running_elements_and_hyphenation_still_recorded(pdfs):
    ex = pdf_extract.extract(pdfs["bookmarks"].read_bytes())
    assert ex.removed_elements and ex.hyphenation_joins
    ids = {b["id"] for b in ex.blocks}
    for j in ex.hyphenation_joins:
        assert j["block_id"] in ids
        block = next(b for b in ex.blocks if b["id"] == j["block_id"])
        assert 0 <= j["offset"] <= len(block["text"])


# --- marginal pagination (US7, FR-007) -------------------------------------------------------------------------

def test_margin_numbers_are_locators_not_body_text(tmp_path):
    from tests.fixtures.make_pdfs import folio_book

    ex = pdf_extract.extract(folio_book(tmp_path).read_bytes())
    margins = [r for r in ex.removed_elements if r["reason"] == "margin_number"]
    assert [r["text"] for r in margins] == [f"H. {54 + n}" for n in range(10)]
    texts = {b["id"]: b["text"] for b in ex.blocks}
    assert not any("H. 5" in t or "H. 6" in t for t in texts.values())
    for r in margins:
        assert r["block_id"] in texts and 0 <= r["offset"] <= len(texts[r["block_id"]])
