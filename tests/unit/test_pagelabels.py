"""Printed page numbers (research R3b, FR-006, US6-4)."""

from philreader.ingest.pagelabels import assign_labels, roman


def pages(n, labels=None):
    return [{"file_index": i, "label": (labels[i] if labels else None)} for i in range(n)]


def number(page, text, y=610):
    return {"page_index": page, "bbox": [200, y, 220, y + 8], "text": text, "reason": "page_number"}


def test_pdf_labels_used_when_defined():
    numbering, labels, warnings = assign_labels(pages(4, ["i", "ii", "1", "2"]), [])
    assert numbering == "labels"
    assert labels == ["i", "ii", "1", "2"]
    assert warnings == []


def test_inferred_from_removed_arabic_numbers_with_constant_offset():
    removed = [number(i, str(i + 37)) for i in range(6)]
    removed.append({"page_index": 2, "bbox": [54, 30, 300, 40], "text": "THE LOGIC 1817", "reason": "running_header_footer"})
    numbering, labels, warnings = assign_labels(pages(8), removed)
    assert numbering == "inferred"
    assert labels == [str(37 + i) for i in range(8)]  # the mapping is extended to every page
    assert warnings == []


def test_inferred_roman():
    removed = [number(i, roman(i + 3)) for i in range(5)]
    numbering, labels, _ = assign_labels(pages(5), removed)
    assert numbering == "inferred"
    assert labels == ["iii", "iv", "v", "vi", "vii"]


def test_needs_five_consecutive_pages():
    removed = [number(i, str(i + 10)) for i in range(4)]
    numbering, labels, warnings = assign_labels(pages(6), removed)
    assert numbering == "file_index"
    assert labels == [None] * 6
    assert warnings == ["page_numbering_fallback"]


def test_inconsistent_offsets_fall_back():
    removed = [number(i, str(v)) for i, v in enumerate([5, 9, 7, 30, 12, 2])]
    assert assign_labels(pages(6), removed)[0] == "file_index"


def test_on_generated_pdfs(tmp_path):
    from philreader.ingest.pdf_extract import extract
    from tests.fixtures.make_pdfs import plain, without_bookmarks

    ex = extract(without_bookmarks(tmp_path).read_bytes())
    numbering, labels, _ = assign_labels(ex.pages, ex.removed_elements)
    assert numbering == "inferred" and labels[0] == "37"
    ex = extract(plain(tmp_path).read_bytes())
    assert assign_labels(ex.pages, ex.removed_elements)[0] == "file_index"
