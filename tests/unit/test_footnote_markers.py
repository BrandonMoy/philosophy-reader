"""Footnote marker separation (specs/002-source-repair research R4, SC-002)."""

import random

from philreader.ingest.footnote_markers import separate


def body(text, page=0, id="b1", breaks=None):
    return {"id": id, "kind": "paragraph", "text": text, "page_index": page, "page_breaks": breaks or []}


def note(text, page=0, id="n1"):
    return {"id": id, "kind": "note", "text": text, "page_index": page, "page_breaks": []}


def run(blocks):
    return separate(blocks)


def test_digit_marker_matching_a_note_is_separated_and_linked():
    out = run([body("We read the Dasein2 of things."), note("2 A remark.")])
    assert out.blocks[0]["text"] == "We read the Dasein of things."
    m = out.markers[0]
    assert (m["original"], m["marker"], m["offset"], m["linked"], m["note_block_id"]) == \
        ("Dasein2", "2", 18, True, "n1")


def test_letter_marker_after_punctuation_needs_a_matching_note():
    blocks = [body("It is of a kind.t Then more."), note("t Note text.")]
    out = run(blocks)
    assert out.blocks[0]["text"] == "It is of a kind. Then more."
    assert out.markers[0]["marker"] == "t" and out.markers[0]["linked"]
    # no note starting with t: untouched
    out = run([body("It is of a kind.t Then more."), note("1 Other.")])
    assert out.blocks[0]["text"] == "It is of a kind.t Then more." and out.unlinked == 1


def test_roman_and_symbol_markers_match_exactly():
    out = run([body("First point.ii Second point* here."), note("ii Roman note."), note("* Star note.", id="n2")])
    assert out.blocks[0]["text"] == "First point. Second point here."
    assert sorted(m["marker"] for m in out.markers) == ["*", "ii"]
    out = run([body("First point.ii more."), note("i Different.")])
    assert "ii" in out.blocks[0]["text"]


def test_ordinary_words_and_numbers_are_never_touched():
    text = "The tit sat in section 12 of 1927, as ii or in the year 1927."
    out = run([body(text), note("1 Note."), note("2 Note.", id="n2")])
    assert out.blocks[0]["text"] == text and out.markers == []


def test_unmatched_candidates_are_counted_and_left_in_text():
    out = run([body("The Dasein7 stands."), note("2 Other note.")])
    assert out.blocks[0]["text"] == "The Dasein7 stands."
    assert out.unlinked == 1 and out.markers[0]["linked"] is False


def test_matching_is_per_logical_page():
    blocks = [body("A thing3 here.", page=0, id="b1"), note("3 on page one.", page=1, id="n1")]
    out = run(blocks)
    assert out.blocks[0]["text"] == "A thing3 here."      # the note is on another page


def test_page_breaks_and_hyphenation_offsets_shift():
    b = body("One two2 three four five.", breaks=[{"offset": 10, "page_index": 1}])
    b["joins"] = []
    out = run([b, note("2 note.", page=0), note("2 note.", page=1, id="n2")])
    assert out.blocks[0]["text"] == "One two three four five."
    assert out.blocks[0]["page_breaks"][0]["offset"] == 9


def test_a_note_is_consumed_once():
    out = run([body("Alpha2 and beta2 together."), note("2 One note.")])
    assert out.blocks[0]["text"] == "Alpha and beta2 together."
    assert out.unlinked == 1


def test_at_least_95_percent_of_seeded_markers_are_separated():
    rng = random.Random(3)
    words = "the nature of being and time is a question about what things are".split()
    blocks, expected = [], 0
    for page in range(40):
        marker = str(rng.randrange(1, 9))
        ws = [rng.choice(words) for _ in range(15)]
        k = rng.randrange(1, 14)
        ws[k] += marker
        blocks += [body(" ".join(ws), page=page, id=f"b{page}"), note(f"{marker} A note.", page=page, id=f"n{page}")]
        expected += 1
    out = run(blocks)
    done = sum(1 for m in out.markers if m["linked"])
    assert done / expected >= 0.95
    assert not any(ch.isdigit() for b in out.blocks if b["kind"] == "paragraph" for ch in b["text"])
