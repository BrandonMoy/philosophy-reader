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


# --- two-page spreads --------------------------------------------------------------------------

from philreader.ingest.cleanup import (build_blocks, detect_spreads, page_lefts, sheet_layout,  # noqa: E402
                                       split_footnotes, split_sheet)

SW, SH = 760, 612


def column(page, x, n=20, y=60):
    side = "Left" if x < SW / 2 else "Right"
    return [Line(page=page, text=f"{side} page body text, line {i}, filling the column width.", x0=x, y0=y + 13 * i, x1=x + 300, y1=y + 13 * i + 10, size=10, bold=False)
            for i in range(n)]


def corner(page, x, text):
    return Line(page=page, text=text, x0=x, y0=30, x1=x + 10, y1=38, size=8, bold=False)


def spread_sheet(page, numbers=True):
    lines = column(page, 52) + column(page, 408)
    if numbers:
        lines += [corner(page, 52, str(10 + 2 * page)), corner(page, 698, str(11 + 2 * page))]
    return lines


def test_landscape_sheet_with_gutter_and_corner_numbers_is_split():
    gutters, warnings = detect_spreads([spread_sheet(0), spread_sheet(1)], [(SW, SH)] * 2)
    assert all(g is not None and 352 < g < 408 for g in gutters)
    assert warnings == []
    left, right = split_sheet(spread_sheet(0), gutters[0])
    assert all(l.x0 < 380 and l.half == 0 for l in left) and all(l.x0 > 380 and l.half == 1 for l in right)
    assert all(l.page == 0 for l in left + right)   # file page index is kept


def test_portrait_two_column_page_is_not_split():
    lines = [Line(0, l.text, l.x0 * 0.55, l.y0, l.x1 * 0.55, l.y1, l.size, False) for l in spread_sheet(0)]
    gutters, warnings = detect_spreads([lines], [(432, 648)])
    assert gutters == [None] and warnings == []


def test_landscape_single_wide_column_is_not_split():
    lines = [Line(0, "A wide line " * 8, 60, 60 + 13 * i, 700, 70 + 13 * i, 10, False) for i in range(30)]
    lines += [corner(0, 375, "1")]
    assert detect_spreads([lines], [(SW, SH)]) == ([None], [])


def test_disagreeing_signals_are_not_split_and_warned():
    # Gutter and text on both sides, but no page numbers or headers in the corners anywhere.
    gutters, warnings = detect_spreads([spread_sheet(0, numbers=False)], [(SW, SH)])
    assert gutters == [None]
    assert len(warnings) == 1 and warnings[0].startswith("spread_uncertain: file pages 1 ")


def test_half_empty_sheet_is_split_like_the_confirmed_spreads():
    half_empty = column(2, 52, n=8)                       # chapter end: right page blank
    gutters, warnings = detect_spreads([spread_sheet(0), spread_sheet(1), half_empty], [(SW, SH)] * 3)
    assert gutters[2] == gutters[0] and warnings == []
    assert sheet_layout(half_empty, SW, SH).corners is False


def test_repeat_counting_counts_sheets_not_halves():
    # A line at the top of both halves of one sheet only is not a running header...
    def halves(sheet, top):
        return [[L(sheet, 30, top), L(sheet, 100, "Body.")], [L(sheet, 30, top, x=420), L(sheet, 100, "Body.", x=420)]]
    pages = halves(0, "Once on this sheet") + [[L(s, 100, "Body.")] for s in range(1, 6)]
    kept, removed = classify_running(pages, [SH] * len(pages), sheet_of=[0, 0, 1, 2, 3, 4, 5])
    assert removed == []
    # ...while the same header on every sheet is, once per half.
    pages = [h for s in range(4) for h in halves(s, "BEING AND TIME")]
    kept, removed = classify_running(pages, [SH] * 8, sheet_of=[0, 0, 1, 1, 2, 2, 3, 3])
    assert len(removed) == 8 and all(r["reason"] == "running_header_footer" for r in removed)


def test_margin_numbers_and_punctuation_specks_removed_and_recorded():
    lines = [L(0, 100 + 13 * i, "A line of body text that spans the column.", x=52) for i in range(5)]
    for l in lines:
        l.x1 = 362
    lines.insert(2, Line(0, "55", 727, 126, 737, 136, 10, False))     # outer-margin page number
    lines.insert(4, Line(0, "' ,", 600, 140, 610, 156, 12.8, False))  # OCR dust
    kept, removed = classify_running([lines], [SH])
    assert [l.text for l in kept[0]] == ["A line of body text that spans the column."] * 5
    assert [(r["reason"], r["text"]) for r in removed] == [("margin_number", "55"), ("ocr_noise", "' ,")]


def ocr_page():
    body = [Line(0, f"Body line {i} of the page with ordinary words.", 52, 60 + 12 * i, 362, 72 + 12 * i, 10.1, False)
            for i in range(30)]
    notes = [Line(0, "l 'Zum existierenden Dasein gehört die Jemeinigkeit", 60, 440, 360, 450, 8.4, False),
             Line(0, "von Eigentlichkeit und Uneigentlichkeit.'", 51, 448, 360, 458, 8.4, False),
             Line(0, "s'… \"an\" bedeutet: ich bin gewohnt, vertraut mit", 60, 456, 360, 468, 10.3, False),
             Line(0, "In Grimm's second article he adds a further remark", 60, 465, 360, 475, 8.4, False),
             Line(0, "on the plural \"unnum\", which expressed \"amo\".", 51, 473, 360, 483, 8.4, False)]
    return body, notes


def test_ocr_footnotes_without_rule_split_per_marker():
    body, notes = ocr_page()
    got_body, got_notes = split_footnotes(body + notes, rules=[], height=SH, body_size=10.1)
    assert got_body == body
    assert [[l.text[:6] for l in n] for n in got_notes] == [["l 'Zum", "von Ei"], ["s'… \"a", "In Gri", "on the"]]


def test_small_type_without_marker_is_not_a_note():
    body, notes = ocr_page()
    unmarked = [Line(0, "A quotation in smaller type", 60, 440 + 9 * i, 360, 448 + 9 * i, 8.4, False) for i in range(3)]
    got_body, got_notes = split_footnotes(body + unmarked, rules=[], height=SH, body_size=10.1)
    assert got_notes == [] and got_body == body + unmarked


def H(page, half, y, text, x=None, size=10.0):
    x = (52 if half == 0 else 403) if x is None else x
    return Line(page=page, text=text, x0=x, y0=y, x1=x + 300, y1=y + size, size=size, bold=False, half=half)


def test_hyphen_joins_only_at_the_continuation_between_halves():
    left = [H(0, 0, 60, "The compound expression indicates a unitary"), H(0, 0, 72, "datum; the pheno-")]
    right = [H(0, 1, 60, "menal datum is one which may be looked at"), H(0, 1, 72, "in three ways."),
             H(0, 1, 84, "Indented new paragraph begins here.", x=413)]
    lefts = page_lefts([left, right], 10.0)
    assert lefts == [52.0, 403.0]
    blocks = build_blocks([left, right], body_size=10.0, left=lefts)
    assert [b.text for b in blocks] == [
        "The compound expression indicates a unitary datum; the phenomenal datum is one which may be looked at "
        "in three ways.", "Indented new paragraph begins here."]
    assert blocks[0].joins[0]["original"] == "pheno-\nmenal"
    assert blocks[0].page_breaks == []          # same file page


def test_right_half_indented_start_is_a_new_paragraph():
    left = [H(0, 0, 60, "A paragraph that ends on the left page."), H(0, 0, 72, "Its last line.")]
    right = [H(0, 1, 60, "A new paragraph on the right page.", x=413), H(0, 1, 72, "It goes on"),
             H(0, 1, 84, "for two more lines.")]
    blocks = build_blocks([left, right], body_size=10.0, left=page_lefts([left, right], 10.0))
    assert [b.text for b in blocks] == ["A paragraph that ends on the left page. Its last line.",
                                        "A new paragraph on the right page. It goes on for two more lines."]


def test_ocr_line_cut_into_words_and_size_outlier_stay_in_paragraph():
    lines = [H(0, 1, 457, "Being-in, on the other hand, is a state of Dasein's Being; it is an", x=414),
             Line(0, "existentiale. So", 403.6, 469.2, 483.0, 482, 10.6, False, 1),
             Line(0, "one", 491.9, 469.2, 506.5, 482, 9.8, False, 1),
             Line(0, "cannot", 515.4, 469.2, 544.0, 482, 9.8, False, 1),
             H(0, 1, 481, "think of it as the Being-present-at-hand of a Thing.", x=403.8)]
    lines[0].size = lines[-1].size = 9.8
    blocks = build_blocks([lines], body_size=9.8, left=403.0)
    assert [b.text for b in blocks] == ["Being-in, on the other hand, is a state of Dasein's Being; it is an existentiale. "
                                        "So one cannot think of it as the Being-present-at-hand of a Thing."]
