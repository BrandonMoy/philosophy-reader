"""Pasted-text import (FR-001, FR-002, FR-004, data-model Conventions)."""

import pytest

from philreader.db.connection import loads, sha256_nfc
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import units as units_repo
from philreader.ingest.text_import import import_text
from tests.conftest import read_text

TEXT = "First paragraph. It has two sentences.\n\nSecond paragraph\nwraps a line.\n\n\n  Third one!  \n"


def test_paragraphs_split_on_blank_lines_and_stored_exactly(db, profile):
    res = import_text(db, profile, title="Demo", text=TEXT)
    doc = docs_repo.get_document(db, res.document_id)
    assert doc["kind"] == "text"
    assert doc["page_numbering"] == "none"
    assert doc["profile_id"] == "philosophy"
    assert doc["original_sha256"] == sha256_nfc(TEXT)
    assert doc["original_path"] is None
    blocks = units_repo.blocks_for_unit(db, res.reading_unit_ids[0])
    assert [b["text"] for b in blocks] == [
        "First paragraph. It has two sentences.", "Second paragraph\nwraps a line.", "Third one!"]
    assert [b["kind"] for b in blocks] == ["paragraph"] * 3
    assert [b["word_count"] for b in blocks] == [6, 5, 2]
    assert blocks[0]["text_sha256"] == sha256_nfc(blocks[0]["text"])
    ext = docs_repo.latest_extraction(db, res.document_id)
    assert ext["raw_text"] == TEXT
    assert ext["extractor_version"].startswith("philreader-text")


def test_boundary_set_is_confirmed_paste(db, profile):
    res = import_text(db, profile, title="Demo", text=TEXT)
    bs = docs_repo.latest_boundary_set(db, res.document_id)
    assert bs["source"] == "paste"
    assert bs["status"] == "confirmed"
    unit = units_repo.get_unit(db, res.reading_unit_ids[0])
    assert unit["title"] == "Demo"
    assert unit["boundary_set_id"] == bs["id"]
    blocks = units_repo.blocks_for_unit(db, unit["id"])
    assert unit["text_sha256"] == sha256_nfc("\n\n".join(b["text"] for b in blocks))


def test_text_is_nfc(db, profile):
    res = import_text(db, profile, title="N", text="Bewußtsein ä priori.")
    block = units_repo.blocks_for_unit(db, res.reading_unit_ids[0])[0]
    assert block["text"] == "Bewußtsein ä priori."


def test_sentences_and_chunks_created(db, profile):
    res = import_text(db, profile, title="Demo", text=TEXT)
    unit_id = res.reading_unit_ids[0]
    blocks = units_repo.blocks_for_unit(db, unit_id)
    s = units_repo.sentences_for_block(db, blocks[0]["id"])
    assert [(x["start"], x["end"], x["label"]) for x in s] == [(0, 16, "s1.1"), (17, 38, "s1.2")]
    chunks = chunks_repo.chunks_for_unit(db, unit_id)
    assert len(chunks) == 3
    assert all(c["status"] == "none" and c["shown_version_id"] is None for c in chunks)
    assert chunks[0]["text_sha256"] == sha256_nfc(blocks[0]["text"])


def test_optional_boundaries_make_several_units(db, profile):
    res = import_text(db, profile, title="Demo", text=TEXT, boundaries=[0, 2])
    assert len(res.reading_unit_ids) == 2
    first = units_repo.blocks_for_unit(db, res.reading_unit_ids[0])
    second = units_repo.blocks_for_unit(db, res.reading_unit_ids[1])
    assert len(first) == 2 and len(second) == 1
    assert second[0]["text"] == "Third one!"
    assert second[0]["seq"] == 0  # block order restarts per unit
    bs = docs_repo.latest_boundary_set(db, res.document_id)
    assert len(loads(bs["boundaries"])) == 2


@pytest.mark.parametrize("bad", [[1], [0, 0], [0, 5], [0, 2, 1]])
def test_invalid_boundaries_rejected(db, profile, bad):
    with pytest.raises(ValueError):
        import_text(db, profile, title="Demo", text=TEXT, boundaries=bad)


def test_reimport_identical_text_returns_existing(db, profile):
    a = import_text(db, profile, title="Demo", text=TEXT)
    b = import_text(db, profile, title="Other title", text=TEXT)
    assert b.document_id == a.document_id
    assert b.reading_unit_ids == a.reading_unit_ids
    assert b.existing is True
    assert len(docs_repo.list_documents(db)) == 1


def test_empty_text_rejected(db, profile):
    with pytest.raises(ValueError):
        import_text(db, profile, title="Empty", text="  \n\n ")


def test_real_fixture(db, profile):
    res = import_text(db, profile, title="Kant", text=read_text("kant_critique_introduction.txt"))
    blocks = units_repo.blocks_for_unit(db, res.reading_unit_ids[0])
    assert len(blocks) == 12
    chunks = chunks_repo.chunks_for_unit(db, res.reading_unit_ids[0])
    split = [c for c in chunks if c["part_of_split"]]
    assert len(split) == 2  # paragraph 9 (266 words) is split in two
