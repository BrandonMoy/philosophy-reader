"""Verdict merge, judge catch rates, gates, and run-level outcomes (research R15.2-R15.4)."""

import pytest

from philreader.evaluation.judges import (CRITERIA, FLAW_TO_CRITERION, catch_rates, check_judge_families, clean_shares,
                                          gate_results, merge_verdicts, run_exit_code)


def verdict(fails=()):
    return {"criteria": [{"id": c, "pass": c not in fails, "source_span": "s" if c in fails else "",
                          "rendering_span": "r" if c in fails else "", "reason": ""} for c in CRITERIA]}


def test_six_criteria():
    assert CRITERIA == ["added_claim", "omitted_claim", "strengthened_or_weakened", "dropped_hedge_or_negation",
                        "added_example", "term_replaced"]


def test_clean_only_if_both_pass_everything():
    m = merge_verdicts(verdict(), verdict())
    assert m == {"clean": True, "flagged": False, "failed": {"j1": [], "j2": []}}
    m = merge_verdicts(verdict(["added_claim"]), verdict(["added_claim"]))
    assert m["clean"] is False and m["flagged"] is False
    m = merge_verdicts(verdict(), verdict(["omitted_claim"]))  # disagreement
    assert m["clean"] is False and m["flagged"] is True
    m = merge_verdicts(verdict(["added_claim"]), verdict(["omitted_claim"]))  # disagree on which criterion
    assert m["clean"] is False and m["flagged"] is True


def test_missing_or_malformed_verdict_is_not_clean():
    m = merge_verdicts(verdict(), {"criteria": []})
    assert m["clean"] is False


def seeded(type_, j1_fails, j2_fails):
    return {"type": type_, "verdicts": {"sonnet": verdict(j1_fails), "haiku": verdict(j2_fails)}}


def test_catch_rates_overall_per_type_and_pair():
    crit = FLAW_TO_CRITERION
    items = [
        seeded("dropped_hedge", [crit["dropped_hedge"]], [crit["dropped_hedge"]]),
        seeded("dropped_hedge", [crit["dropped_hedge"]], []),
        seeded("added_example", ["added_claim"], [crit["added_example"]]),  # j1 failed the wrong criterion
        seeded("added_example", [crit["added_example"]], [crit["added_example"]]),
    ]
    rates = catch_rates(items, ["sonnet", "haiku"])
    assert rates["sonnet"]["overall"] == pytest.approx(0.75)
    assert rates["sonnet"]["by_type"] == {"dropped_hedge": 1.0, "added_example": 0.5}
    assert rates["haiku"]["overall"] == pytest.approx(0.75)
    assert rates["haiku"]["by_type"]["dropped_hedge"] == 0.5
    assert rates["pair"]["overall"] == pytest.approx(1.0)


def test_gates():
    good = {"overall": 0.95, "by_type": {"a": 0.9, "b": 0.85}}
    low_overall = {"overall": 0.89, "by_type": {"a": 0.9, "b": 0.9}}
    low_type = {"overall": 0.93, "by_type": {"a": 1.0, "b": 0.79}}
    g = gate_results({"sonnet": good, "haiku": good, "pair": good})
    assert g["passed"] is True
    assert gate_results({"sonnet": low_overall, "haiku": good, "pair": good})["passed"] is False
    g = gate_results({"sonnet": good, "haiku": low_type, "pair": good})
    assert g["passed"] is False and "haiku" in g["failures"][0]
    assert gate_results({"sonnet": good, "haiku": good, "pair": good}, overall=0.96)["passed"] is False


def test_judge_family_must_differ_from_renderer():
    check_judge_families("opus", ["sonnet", "haiku"])
    with pytest.raises(ValueError):
        check_judge_families("sonnet", ["sonnet", "haiku"])
    with pytest.raises(ValueError):
        check_judge_families("opus", ["haiku", "haiku"])


def test_clean_shares_by_kind():
    results = ([{"kind": "initial", "clean": True}] * 19 + [{"kind": "initial", "clean": False}]
               + [{"kind": "sentence", "clean": True}] * 10
               + [{"kind": "repaired", "clean": True}] * 9 + [{"kind": "repaired", "clean": False}])
    shares = clean_shares(results)
    assert shares == {"initial": 0.95, "sentence": 1.0, "repaired": 0.9}


def test_exit_codes():
    assert run_exit_code(judges_valid=True, shares={"initial": 0.96, "sentence": 1.0, "repaired": 0.95}) == 0
    assert run_exit_code(judges_valid=True, shares={"initial": 0.96, "sentence": 0.94, "repaired": 1.0}) == 5
    assert run_exit_code(judges_valid=False, shares={"initial": 1.0, "sentence": 1.0, "repaired": 1.0}) == 4
    assert run_exit_code(judges_valid=False, shares={"initial": 0.5, "sentence": 1.0, "repaired": 1.0}) == 4
    # A kind with no items does not fail the run.
    assert run_exit_code(judges_valid=True, shares={"initial": 0.97, "sentence": None, "repaired": None}) == 0
