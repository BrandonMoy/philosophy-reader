"""Deterministic cleanup (research R3a): running elements, hyphenation."""

from philreader.ingest.cleanup import Line, classify_running, join_lines


def L(page, y, text, x=54, size=10.5):
    return Line(page=page, text=text, x0=x, y0=y, x1=x + 200, y1=y + size, size=size, bold=False)


def make_pages(n=12, height=648):
    pages = []
    for p in range(n):
        pages.append([
            L(p, 30, f"THE CRITIQUE OF PURE REASON {p + 1}" if p % 2 else "INTRODUCTION"),   # running header
            L(p, 100, f"Body text on page {p} with plenty of words."),
            L(p, 114, "More body text that continues."),
            L(p, 610, str(p + 37)),                                                     # lone page number
        ])
    return pages


def test_running_elements_removed_and_recorded():
    pages = make_pages()
    kept, removed = classify_running(pages, heights=[648] * 12)
    for p in kept:
        assert [l.text for l in p][0].startswith("Body text")
        assert len(p) == 2
    reasons = {r["reason"] for r in removed}
    assert reasons == {"running_header_footer", "page_number"}
    assert len(removed) == 12 * 2
    r = removed[0]
    assert {"page_index", "bbox", "text", "reason"} <= set(r)


def test_header_must_repeat_and_be_in_band():
    pages = make_pages()
    pages[3].insert(1, L(3, 300, "THE CRITIQUE OF PURE REASON 4"))   # same text mid-page is body
    pages[5].insert(1, L(5, 32, "A one-off line at the top"))         # in band but not repeating
    kept, removed = classify_running(pages, heights=[648] * 12)
    assert "THE CRITIQUE OF PURE REASON 4" in [l.text for l in kept[3]]
    assert "A one-off line at the top" in [l.text for l in kept[5]]


def test_roman_page_number_removed():
    pages = [[L(p, 100, "Body."), L(p, 612, ["i", "ii", "iii", "iv"][p])] for p in range(4)]
    kept, removed = classify_running(pages, heights=[648] * 4)
    assert all(len(p) == 1 for p in kept)
    assert all(r["reason"] == "page_number" for r in removed)


def test_hyphen_joined_only_line_final_with_lowercase_start():
    lines = [L(0, 100, "the phenom-"), L(0, 114, "enology of spirit is a Self-"), L(0, 128, "Consciousness")]
    text, joins, _ = join_lines(lines, document_text="")
    assert text == "the phenomenology of spirit is a Self- Consciousness"
    assert [(j["original"], j["joined"], j["rule"]) for j in joins] == [
        ("phenom-\nenology", "phenomenology", "joined")]


def test_hyphen_kept_when_hyphenated_form_appears_elsewhere():
    doc = "Elsewhere we read of self-conscious thought."
    lines = [L(0, 100, "the self-"), L(0, 114, "conscious mind")]
    text, joins, _ = join_lines(lines, document_text=doc)
    assert text == "the self-conscious mind"
    assert joins[0]["rule"] == "kept_hyphen"
    assert joins[0]["joined"] == "self-conscious"


def test_body_words_otherwise_unchanged():
    lines = [L(0, 100, "Knowledge à priori,"), L(0, 114, "“Every change has a cause,” is impure.")]
    text, joins, _ = join_lines(lines, document_text="")
    assert text == "Knowledge à priori, “Every change has a cause,” is impure."
    assert joins == []


def test_page_break_offset_recorded():
    lines = [L(0, 600, "end of page one and"), L(1, 80, "start of page two.")]
    text, _, breaks = join_lines(lines, document_text="")
    assert text == "end of page one and start of page two."
    assert breaks == [{"offset": len("end of page one and "), "page_index": 1}]
