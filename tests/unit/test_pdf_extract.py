"""PDF extraction: spans -> lines -> blocks (research R3, R3a; US3-5)."""

import pymupdf
import pytest

from philreader.ingest.pdf_extract import EXTRACTOR_VERSION, NoTextLayer, extract
from tests.conftest import read_text


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("Fixture PDFs ä"))


def body_texts(ex):
    return [b["text"] for b in ex.blocks if b["kind"] == "paragraph"]


def test_paragraph_text_is_exact_after_cleanup(pdfs):
    ex = extract(pdfs["bookmarks"].read_bytes())
    texts = body_texts(ex)
    for name in ("kant_critique_introduction.txt", "hegel_logic_chapter1.txt", "nietzsche_bge_chapter1.txt"):
        for para in read_text(name).strip().split("\n\n"):
            assert para in texts, f"paragraph not reconstructed exactly: {para[:80]!r}"


def test_headings_are_separate_blocks(pdfs):
    ex = extract(pdfs["bookmarks"].read_bytes())
    headings = [b["text"] for b in ex.blocks if b["kind"] == "heading"]
    assert "Kant: Introduction" in headings
    assert "Hegel: Logic, Chapter I" in headings
    h = next(b for b in ex.blocks if b["text"] == "Kant: Introduction")
    assert h["style"]["size"] > 14 and h["style"]["bold"] is True
    assert h["page_index"] == 2


def test_cross_page_paragraph_joined_with_page_break_offset(pdfs):
    ex = extract(pdfs["bookmarks"].read_bytes())
    spanning = [b for b in ex.blocks if b["page_breaks"]]
    assert spanning, "some paragraph should continue across a page"
    b = spanning[0]
    brk = b["page_breaks"][0]
    assert brk["page_index"] == b["page_index"] + 1
    assert 0 < brk["offset"] < len(b["text"])
    assert b["text"][brk["offset"] - 1] == " " or b["text"][brk["offset"]] != " "


def test_footnotes_are_note_blocks_never_merged(pdfs):
    ex = extract(pdfs["headings"].read_bytes())
    notes = [b for b in ex.blocks if b["kind"] == "note"]
    assert [n["text"] for n in notes] == ["1 Meiklejohn renders Erkenntniss as cognition or knowledge.",
                                          "* Zimmern's translation, 1906."]
    for b in ex.blocks:
        if b["kind"] != "note":
            assert "Meiklejohn renders" not in b["text"] and "Zimmern's translation" not in b["text"]
    # Body blocks keep source order (block seq order).
    seqs = [i for i, b in enumerate(ex.blocks)]
    assert seqs == sorted(seqs)


def test_no_text_layer_detected(pdfs):
    with pytest.raises(NoTextLayer):
        extract(pdfs["scan"].read_bytes())


def test_extractor_version_records_pymupdf(pdfs):
    ex = extract(pdfs["bookmarks"].read_bytes())
    assert ex.extractor_version.startswith(EXTRACTOR_VERSION)
    assert pymupdf.VersionBind in ex.extractor_version


def test_pages_and_toc(pdfs):
    ex = extract(pdfs["bookmarks"].read_bytes())
    assert len(ex.pages) == 14
    assert ex.pages[2]["label"] == "1"
    assert ex.pages[0]["label"] == "i"
    assert [t["title"] for t in ex.toc] == ["Kant: Introduction", "Hegel: Logic, Chapter I",
                                            "Nietzsche: Prejudices of Philosophers"]
    assert ex.toc[0]["page_index"] == 2 and ex.toc[0]["y"] == pytest.approx(82, abs=2)


def test_paragraph_break_rules_on_synthetic_lines():
    from philreader.ingest.cleanup import Line, build_blocks

    def L(y, text, x=54, size=10.5, page=0):
        return Line(page=page, text=text, x0=x, y0=y, x1=300, y1=y + size, size=size, bold=False)

    lines = [L(100, "First line of a", x=72), L(114, "paragraph."),
             L(140, "After a big gap."),                       # gap 26 > 1.4 x 14 -> new block
             L(154, "Smaller type line.", size=8.0),           # font-size change -> new block
             L(166, "Indented new one.", x=72)]                # indent -> new block
    blocks = build_blocks([lines], body_size=10.5, left=54)
    assert [b.text for b in blocks] == ["First line of a paragraph.", "After a big gap.", "Smaller type line.",
                                        "Indented new one."]
