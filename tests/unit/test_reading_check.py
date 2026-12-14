"""Unreported and unplaced readings of damaged text (specs/003 research R12, FR-021)."""

from philreader.checks.foreign import candidates
from philreader.checks.readings import check


def run(source, rendering, readings=(), unplaced=(), entries=()):
    sentences = [("s1", source)]
    return check(sentences=sentences, rendering=rendering, reported=list(readings), unplaced=list(unplaced),
                 entries=list(entries), candidates=candidates(sentences, [], list(entries)))


def test_an_unreported_reading_flags():
    got = run("It wiH happen.", "It will happen.")
    assert got == [{"source": "wiH", "source_sentence_id": "s1", "reason": "unreported"}]
    assert run("The w0rld turns.", "The world turns.")[0]["source"] == "w0rld"


def test_a_reported_or_kept_word_does_not():
    assert run("It wiH happen.", "It will happen.", readings=[{"word": "wiH"}]) == []
    assert run("It wiH happen.", "It wiH happen.") == []


def test_a_trailing_footnote_marker_on_a_kept_word_is_not_damage():
    assert run("We meet Dasein2 here.", "Here we meet Dasein.") == []
    assert run("We meet Dasein2 here.", "Here we meet it.")[0]["source"] == "Dasein2"


def test_numbers_and_page_marks_are_not_damage():
    assert run("In 1927, on the 2nd page, see H.54 and §12a.", "Back then, see there.") == []


def test_an_unplaced_reading_flags():
    got = run("Plain words only.", "Just plain words.", unplaced=[{"source": "ofthe", "source_sentence_id": None}])
    assert got == [{"source": "ofthe", "source_sentence_id": None, "reason": "unplaced"}]
