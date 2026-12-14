"""Scoring logic of the source-repair evaluation (offline; specs/002-source-repair research R10, SC-004)."""

from pathlib import Path

from philreader.evaluation.source_repair_eval import load_cases, score_case, summarize

ORIGINAL = "The will of the human being is free and the world stays open to him"
DAMAGED = "The wiH of the hurnan being is free andthe world stays open to him"
ITEMS = [{"damaged": "wiH", "correct": "will", "kind": "case_flip"},
         {"damaged": "hurnan", "correct": "human", "kind": "misread"},
         {"damaged": "andthe", "correct": "and the", "kind": "run_together"}]


def test_perfect_repair_scores_one():
    s = score_case(ORIGINAL, DAMAGED, ORIGINAL, ITEMS)
    assert (s["errors"], s["fixed"], s["changed_correct"]) == (3, 3, 0)
    assert s["fix_rate"] == 1.0 and s["false_change_rate"] == 0.0


def test_no_repair_fixes_nothing_and_changes_nothing():
    s = score_case(ORIGINAL, DAMAGED, DAMAGED, ITEMS)
    assert s["fixed"] == 0 and s["fix_rate"] == 0.0 and s["changed_correct"] == 0


def test_partial_repair_and_by_kind():
    repaired = "The will of the human being is free andthe world stays open to him"
    s = score_case(ORIGINAL, DAMAGED, repaired, ITEMS)
    assert s["fixed"] == 2 and s["errors"] == 3
    assert s["by_kind"]["run_together"] == {"errors": 1, "fixed": 0}
    assert s["by_kind"]["misread"] == {"errors": 1, "fixed": 1}


def test_changing_correct_words_is_counted_even_when_errors_are_fixed():
    repaired = ORIGINAL.replace(" is free", " was free").replace("open to him", "open for him")
    s = score_case(ORIGINAL, DAMAGED, repaired, ITEMS)
    assert s["fixed"] == 3 and s["changed_correct"] == 2
    assert 0.1 < s["false_change_rate"] < 0.25


def test_protected_strings_must_survive():
    original = "We say [In-sein] and colo here"
    damaged = "We say [In-sein] and colo hcre"
    ok = score_case(original, damaged, original, [{"damaged": "hcre", "correct": "here", "kind": "misread"}],
                    ["[In-sein]", "colo"])
    assert ok["protected_changed"] == []
    bad = score_case(original, damaged, "We say [In-Sein] and cola here",
                     [{"damaged": "hcre", "correct": "here", "kind": "misread"}], ["[In-sein]", "colo"])
    assert bad["protected_changed"] == ["[In-sein]", "colo"]


def test_marker_items_are_ignored():
    original, damaged = "the nature of things", "the nature3 of things"
    s = score_case(original, damaged, damaged, [{"damaged": "nature3", "correct": "nature", "kind": "marker"}])
    assert s["errors"] == 0 and s["changed_correct"] == 0


def test_marker_items_are_ignored_when_punctuation_follows():
    original, damaged = "as written. Then anew, we go", "as written1. Then anew2, we go"
    items = [{"damaged": "written1", "correct": "written", "kind": "marker"},
             {"damaged": "anew2", "correct": "anew", "kind": "marker"}]
    s = score_case(original, damaged, damaged, items)
    assert s["errors"] == 0 and s["changed_correct"] == 0


def test_no_damage_in_the_sentences_that_carry_protected_words():
    for c in load_cases():
        for p in c["protected"]:
            assert f"The word {p} stays as written." in c["damaged"], c["id"]


def test_summary_targets():
    good = summarize([score_case(ORIGINAL, DAMAGED, ORIGINAL, ITEMS)])
    assert good["passed"] is True
    bad = summarize([score_case(ORIGINAL, DAMAGED, DAMAGED, ITEMS)])
    assert bad["passed"] is False


def test_committed_cases_are_answer_keyed_public_domain_damage():
    cases = load_cases()
    assert len(cases) >= 6
    for c in cases:
        perfect = score_case(c["original"], c["damaged"], c["original"], c["items"], c["protected"])
        assert perfect["fix_rate"] == 1.0 and perfect["false_change_rate"] == 0.0 and perfect["protected_changed"] == []
        untouched = score_case(c["original"], c["damaged"], c["damaged"], c["items"], c["protected"])
        assert untouched["errors"] > 0 and untouched["fixed"] == 0
    assert "synthetic" in (Path(__file__).resolve().parents[2] / "eval" / "source_repair" / "README.md").read_text(encoding="utf-8").lower()
