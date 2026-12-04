"""Reading-unit boundary proposal and confirmation (research R4, FR-003)."""

import pytest

from philreader.ingest.boundaries import pick_bookmark_level, propose_from_bookmarks, propose_from_headings, snap


def xb(i, page, y=100, kind="paragraph", text="Body text that goes on.", size=10.5, bold=False):
    return {"id": f"b{i}", "seq": i, "kind": kind, "text": text, "page_index": page, "y": y,
            "style": {"size": size, "bold": bold}}


def toc_entry(level, title, page, y=None):
    return {"level": level, "title": title, "page_index": page, "y": y}


def test_bookmark_level_shallowest_with_3_to_60_entries_and_spacing():
    toc = ([toc_entry(1, "Part One", 0), toc_entry(1, "Part Two", 50)]                   # only 2 at level 1
           + [toc_entry(2, f"Chapter {i}", i * 10) for i in range(8)]                    # 8 at level 2, spacing 10
           + [toc_entry(3, f"Section {i}", i) for i in range(80)])                       # 80 at level 3
    assert pick_bookmark_level(toc) == 2
    dense = [toc_entry(1, f"Tiny {i}", i) for i in range(10)]                             # spacing 1 < 3
    assert pick_bookmark_level(dense) is None
    assert pick_bookmark_level([]) is None


def test_bookmarks_snap_to_block_starts():
    blocks = [xb(0, 0, kind="heading", text="Title page"), xb(1, 2, 80, "heading", "Chapter 1"), xb(2, 2, 120),
              xb(3, 5, 300), xb(4, 12, 90, "heading", "Chapter 2"), xb(5, 12, 130), xb(6, 20, 80, "heading", "Chapter 3"),
              xb(7, 20, 120), xb(8, 21, 500, "note", "1 A note.")]
    toc = [toc_entry(1, "Chapter 1", 2, 78), toc_entry(1, "Chapter 2", 12, None), toc_entry(1, "Chapter 3", 20, 79)]
    prop = propose_from_bookmarks(toc, blocks)
    assert prop["source"] == "bookmarks" and prop["inferred"] is False
    assert [(b["block_start_id"], b["title"]) for b in prop["boundaries"]] == [
        ("b1", "Chapter 1"), ("b4", "Chapter 2"), ("b6", "Chapter 3")]


def test_snap_never_splits_a_paragraph_and_skips_notes():
    blocks = [xb(0, 0, 100), xb(1, 0, 400, "note"), xb(2, 1, 100)]
    assert snap(blocks, page_index=0, y=200) == "b2"     # mid-paragraph position snaps to the next block start
    assert snap(blocks, page_index=0, y=None) == "b0"


def test_heading_cues_inferred():
    blocks = [xb(0, 0, 80, "heading", "Chapter 1", 15, True), xb(1, 0, 120)] + \
             [xb(i, i // 3, 100 + i) for i in range(2, 12)] + \
             [xb(12, 4, 300, "heading", "§ 2. The Method of Philosophy", 13, True), xb(13, 4, 330)] + \
             [xb(i, 5 + i // 4, 100) for i in range(14, 20)] + \
             [xb(20, 8, 80, "heading", "Chapter 3", 15, True), xb(21, 8, 120),
              xb(22, 9, 100, "paragraph", "IV", 10.5, False)]
    prop = propose_from_headings(blocks)
    assert prop["source"] == "headings" and prop["inferred"] is True
    titles = [b["title"] for b in prop["boundaries"]]
    assert titles == ["Chapter 1", "§ 2. The Method of Philosophy", "Chapter 3"]


def test_heading_cues_on_generated_pdf(tmp_path):
    from philreader.ingest.pdf_extract import extract
    from tests.fixtures.make_pdfs import without_bookmarks

    ex = extract(without_bookmarks(tmp_path).read_bytes())
    prop = propose_from_headings(ex.blocks)
    assert [b["title"] for b in prop["boundaries"]] == ["Chapter 1", "§ 2. The Method of Philosophy", "Chapter 3"]


def test_confirming_creates_user_set_and_units(db, profile, tmp_path):
    from philreader.db.connection import loads
    from philreader.db.repo import documents as docs_repo
    from philreader.db.repo import units as units_repo
    from philreader.ingest.pdf_import import confirm_boundaries, import_pdf
    from tests.fixtures.make_pdfs import with_bookmarks

    path = with_bookmarks(tmp_path)
    res = import_pdf(db, profile, originals_dir=tmp_path / "originals", data=path.read_bytes(), filename=path.name)
    proposal = docs_repo.latest_boundary_set(db, res.document_id)
    assert (proposal["source"], proposal["status"]) == ("bookmarks", "proposed")
    bounds = loads(proposal["boundaries"])
    edited = [{**bounds[0], "title": "Kant"}, bounds[2]]                 # rename one, remove one
    unit_ids = confirm_boundaries(db, profile, res.document_id, edited)
    confirmed = docs_repo.latest_boundary_set(db, res.document_id, status="confirmed")
    assert (confirmed["source"], confirmed["status"]) == ("user", "confirmed")
    assert docs_repo.latest_boundary_set(db, res.document_id, status="proposed")["id"] == proposal["id"]  # kept
    units = [units_repo.get_unit(db, u) for u in unit_ids]
    assert [u["title"] for u in units] == ["Kant", "Nietzsche: Prejudices of Philosophers"]
    # Hegel's chapter now belongs to the first unit; no paragraph is split.
    first_blocks = [b["text"] for b in units_repo.blocks_for_unit(db, unit_ids[0])]
    assert any(t.startswith("1.] PHILOSOPHY") for t in first_blocks)
    with pytest.raises(ValueError):
        confirm_boundaries(db, profile, res.document_id, [{"block_start_id": "nope", "title": "x", "level": 1}])
