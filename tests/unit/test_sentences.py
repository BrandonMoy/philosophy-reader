"""Sentence segmentation rules (research R5) and the span invariant (data-model SourceSentence)."""

import pytest

from philreader.segment.sentences import load_abbreviations, segment
from tests.conftest import ROOT, TEXTS

ABBR = load_abbreviations(ROOT / "profiles" / "philosophy" / "abbreviations.txt")


def sents(text):
    return [text[s:e] for s, e in segment(text, ABBR)]


def assert_invariant(text, spans):
    assert spans, "at least one sentence"
    prev_end = None
    for s, e in spans:
        assert 0 <= s < e <= len(text)
        assert not text[s].isspace() and not text[e - 1].isspace()
        if prev_end is None:
            assert text[:s].strip() == ""
        else:
            assert prev_end <= s
            assert text[prev_end:s].strip() == "", "gap must be whitespace only"
        prev_end = e
    assert text[prev_end:].strip() == ""


def test_simple_split():
    assert sents("This is one. This is two? Yes! Done.") == [
        "This is one.", "This is two?", "Yes!", "Done."]


@pytest.mark.parametrize("text", [
    "Compare the first edition, cf. the second preface, on this point.",
    "The pure forms, i.e. space and time, are given a priori.",
    "Some concepts, e.g. causality, are categories.",
    "See Kant, Critique, p. 34 for the argument.",
    "See pp. 34–36 and vol. 2 of the edition.",
    "The translation by J. M. D. Meiklejohn is used here.",
    "As argued in § 9. above, the point stands.",
    "The objects of philosophy (cf. § 2. Remark) are the same.",
])
def test_no_break_after_abbreviations_initials_and_sections(text):
    assert sents(text) == [text]


def test_section_number_is_not_its_own_sentence():
    text = "§ 9. Dasein is an entity. It is not a thing."
    assert sents(text) == ["§ 9. Dasein is an entity.", "It is not a thing."]
    text = "1.] PHILOSOPHY misses an advantage. It cannot rest."
    assert sents(text) == ["1.] PHILOSOPHY misses an advantage.", "It cannot rest."]
    text = "1. The Will to Truth tempts us. What questions!"
    assert sents(text) == ["1. The Will to Truth tempts us.", "What questions!"]
    text = "II. The Human Intellect is in Possession of Cognitions. It is so."
    assert sents(text) == ["II. The Human Intellect is in Possession of Cognitions.", "It is so."]


def test_ellipses():
    text = "Thought turns back on itself... and then it stops. The end."
    assert sents(text) == ["Thought turns back on itself... and then it stops.", "The end."]
    text = "Thought turns back on itself… Perhaps it stops. The end."
    assert sents(text) == ["Thought turns back on itself… Perhaps it stops.", "The end."]
    text = "He said, “Thought turns back…” Then he stopped."
    assert sents(text) == ["He said, “Thought turns back…”", "Then he stopped."]


def test_closing_quotes_and_brackets_after_terminal_punctuation():
    text = "We say, “This is natural enough.” But it is not. (It never was.) Then more."
    assert sents(text) == [
        "We say, “This is natural enough.”", "But it is not.", "(It never was.)", "Then more."]
    text = "He asked: \"Is it?\" 'Yes,' came the reply."
    assert sents(text) == ["He asked: \"Is it?\"", "'Yes,' came the reply."]


def test_no_break_inside_parentheses_or_brackets():
    text = "The proposition (Every change has a cause. It is a priori.) is impure. Next."
    assert sents(text) == [
        "The proposition (Every change has a cause. It is a priori.) is impure.", "Next."]
    text = "The editor notes [See above. Compare B 3.] that this holds. Next."
    assert sents(text) == ["The editor notes [See above. Compare B 3.] that this holds.", "Next."]


def test_lowercase_start_does_not_break():
    text = "Knowledge à priori. is a phrase. Knowledge is a posteriori."
    assert sents(text) == ["Knowledge à priori. is a phrase.", "Knowledge is a posteriori."]


def test_foreign_phrases():
    text = "Descartes wrote: Cogito, ergo sum. This is famous. Das Ding an sich. Das ist alles."
    assert sents(text) == [
        "Descartes wrote: Cogito, ergo sum.", "This is famous.", "Das Ding an sich.", "Das ist alles."]


def test_digit_and_opening_quote_starts_break():
    text = "The year was given. 1781 saw the first edition. “Every change” is the example."
    assert sents(text) == [
        "The year was given.", "1781 saw the first edition.", "“Every change” is the example."]


def test_trailing_and_leading_whitespace_and_no_terminal_punctuation():
    text = "  First sentence.   Second without end  "
    spans = segment(text, ABBR)
    assert_invariant(text, spans)
    assert [text[s:e] for s, e in spans] == ["First sentence.", "Second without end"]


@pytest.mark.parametrize("name", [p.name for p in TEXTS.glob("*.txt")])
def test_invariant_on_fixture_texts(name):
    text = (TEXTS / name).read_text(encoding="utf-8")
    for para in text.split("\n\n"):
        if para.strip():
            assert_invariant(para, segment(para, ABBR))


def test_lowercase_abbreviation_also_matches_capitalized():
    assert "cf." in ABBR
    text = "Cf. the second edition on this. Next."
    assert sents(text) == ["Cf. the second edition on this.", "Next."]


def test_kant_paragraph_sentence_count():
    para = (TEXTS / "kant_critique_introduction.txt").read_text(encoding="utf-8").split("\n\n")[1]
    out = sents(para)
    assert out[0] == "That all our knowledge begins with experience there can be no doubt."
    assert out[-1] == ("In respect of time, therefore, no knowledge of ours is antecedent to "
                       "experience, but begins with it.")
    assert len(out) == 3
