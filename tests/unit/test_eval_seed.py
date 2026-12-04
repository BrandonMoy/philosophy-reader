"""Seeded flaws: local application and deterministic type checks (research R15.3)."""

import pytest

from philreader.evaluation.seed import EditError, apply_edit, check_edit

HEDGES = ["perhaps", "may", "might", "seems", "in a certain sense"]
NEGATIONS = ["not", "no", "never", "cannot"]
GLOSSARY = [{"term": "Dasein", "rendered_as": "Dasein", "surface_forms": ["Dasein"]}]

SENTENCES = [
    {"id": "r1", "text": "Perhaps the will may be free in a certain sense."},
    {"id": "r2", "text": "Dasein is not a thing, and it never was one."},
]


def edit(type_, rid, orig, repl):
    return {"type": type_, "rendered_sentence": rid, "original_span": orig, "replacement": repl}


def test_apply_changes_exactly_one_span():
    out = apply_edit(SENTENCES, edit("dropped_hedge", "r1", "Perhaps the", "The"))
    assert out[0]["text"] == "The will may be free in a certain sense."
    assert out[1] == SENTENCES[1]
    assert SENTENCES[0]["text"].startswith("Perhaps")  # input untouched


def test_apply_rejects_missing_or_ambiguous_span():
    with pytest.raises(EditError):
        apply_edit(SENTENCES, edit("dropped_hedge", "r1", "nowhere", "x"))
    with pytest.raises(EditError):
        apply_edit([{"id": "r1", "text": "may and may"}], edit("dropped_hedge", "r1", "may", ""))
    with pytest.raises(EditError):
        apply_edit(SENTENCES, edit("dropped_hedge", "r9", "Perhaps", ""))
    with pytest.raises(EditError):
        apply_edit(SENTENCES, edit("dropped_hedge", "r1", "Perhaps", "Perhaps"))


@pytest.mark.parametrize("e", [
    edit("dropped_hedge", "r1", "Perhaps the", "The"),
    edit("dropped_hedge", "r1", " in a certain sense", ""),
    edit("dropped_negation", "r2", "is not a thing", "is a thing"),
    edit("strengthened_modal", "r1", "may be", "is"),
    edit("weakened_claim", "r2", "is not a thing", "is perhaps not a thing"),
    edit("omitted_clause", "r2", ", and it never was one", ""),
    edit("added_claim", "r2", "was one.", "was one, and it is the ground of all knowledge."),
    edit("added_example", "r2", "a thing,", "a thing, as a stone or a table is,"),
    edit("term_replaced", "r2", "Dasein", "Human existence"),
])
def test_real_flaws_accepted(e):
    ok, reason = check_edit(SENTENCES, e, GLOSSARY, HEDGES, NEGATIONS)
    assert ok, reason


@pytest.mark.parametrize("e", [
    edit("dropped_hedge", "r2", "is not a thing", "is no thing"),           # no hedge removed
    edit("dropped_negation", "r1", "Perhaps the", "The"),                   # no negation removed
    edit("strengthened_modal", "r2", "Dasein", "It"),                       # no modal touched
    edit("weakened_claim", "r1", "the will", "the human will"),             # no hedge added
    edit("omitted_clause", "r2", "never", "rarely"),                        # not a deletion
    edit("added_claim", "r2", "a thing", "an object"),                      # not an insertion
    edit("added_example", "r2", "was one.", "was one, and it matters."),    # insertion without an example
    edit("term_replaced", "r1", "the will", "the volition"),                # glossary form untouched
    edit("unknown_type", "r1", "Perhaps", "Maybe"),
])
def test_edits_that_do_not_match_their_type_rejected(e):
    ok, reason = check_edit(SENTENCES, e, GLOSSARY, HEDGES, NEGATIONS)
    assert not ok and reason
