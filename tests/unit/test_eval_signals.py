"""Deterministic evaluation signals (research R15.2)."""

from philreader.evaluation.signals import compute_signals, cue_misses, flag_passage

HEDGES = ["perhaps", "in a certain sense", "may", "seems"]
NEGATIONS = ["not", "no", "never", "cannot", "nothing"]

SOURCE = [
    {"id": "a", "text": "Perhaps the will is, in a certain sense, free."},
    {"id": "b", "text": "It is not a thing."},
    {"id": "c", "text": "Reason seems to be its own judge."},
]


def rendering(texts_covers):
    return [{"text": t, "covers": c} for t, c in texts_covers]


def test_cue_present_in_source_absent_from_aligned_rendering_is_reported():
    ren = rendering([
        ("The will is, in some way, free.", ["a"]),            # drops "perhaps" and "in a certain sense"
        ("It is not a thing.", ["b"]),
        ("Reason seems to judge itself.", ["c"]),
    ])
    misses = cue_misses(SOURCE, ren, HEDGES, NEGATIONS)
    assert {(m["source_sentence"], m["cue"]) for m in misses} == {("a", "perhaps"), ("a", "in a certain sense")}
    assert all(m["kind"] == "hedge" for m in misses)


def test_negation_dropped_is_reported():
    ren = rendering([("Perhaps the will is, in a certain sense, free.", ["a"]),
                     ("It is a thing.", ["b"]),
                     ("Reason seems to be its own judge.", ["c"])])
    misses = cue_misses(SOURCE, ren, HEDGES, NEGATIONS)
    assert [(m["source_sentence"], m["kind"]) for m in misses] == [("b", "negation")]


def test_any_negation_form_counts_and_cue_in_any_aligned_sentence_counts():
    ren = rendering([("Perhaps, in a certain sense,", ["a"]), ("the will is free.", ["a"]),
                     ("It cannot be a thing.", ["b"]), ("Reason seems to be its own judge.", ["c"])])
    assert cue_misses(SOURCE, ren, HEDGES, NEGATIONS) == []


def test_whole_word_matching():
    src = [{"id": "x", "text": "This mayor is notable."}]
    ren = rendering([("This official is famous.", ["x"])])
    assert cue_misses(src, ren, HEDGES, NEGATIONS) == []


def test_glossary_retention_and_alignment_validity():
    glossary = [{"term": "Dasein", "rendered_as": "Dasein", "surface_forms": ["Dasein"]},
                {"term": "being", "rendered_as": "Being", "surface_forms": ["Sein"]}]
    src = [{"id": "x", "text": "Dasein is an entity."}]
    ren = rendering([("This entity is us.", ["x"])])
    s = compute_signals(src, ren, glossary, HEDGES, NEGATIONS, alignment_valid=True)
    assert s["glossary_missing"] == ["Dasein"]
    assert s["glossary_retention"] == 0.0
    assert s["alignment_valid"] is True
    s = compute_signals(src, rendering([("Dasein is an entity.", ["x"])]), glossary, HEDGES, NEGATIONS,
                        alignment_valid=False)
    assert s["glossary_retention"] == 1.0
    assert s["alignment_valid"] is False


def test_flag_when_cue_hit_and_both_judges_pass():
    signals = {"cue_misses": [{"cue": "perhaps"}], "glossary_missing": [], "alignment_valid": True}
    assert flag_passage(signals, judges_clean=True) == ["cue_check_fired_but_judges_passed"]
    assert flag_passage(signals, judges_clean=False) == []
    assert flag_passage({"cue_misses": [], "glossary_missing": [], "alignment_valid": True}, judges_clean=True) == []
    assert "glossary_term_missing_but_judges_passed" in flag_passage(
        {"cue_misses": [], "glossary_missing": ["Dasein"], "alignment_valid": True}, judges_clean=True)
