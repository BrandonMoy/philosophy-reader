"""The seeded-damage fixture generator is deterministic and its answer key is exact."""

from pathlib import Path

from tests.fixtures.damage import KINDS, make_case

TEXT = (Path(__file__).parents[1] / "fixtures" / "texts" / "kant_critique_introduction.txt").read_text(encoding="utf-8")[:6000]


def test_answer_key_restores_original():
    case = make_case(TEXT, seed=3)
    assert case.items and case.damaged != case.original
    assert case.corrected() == case.original
    for it in case.items:
        assert case.damaged[it.start:it.end] == it.damaged


def test_deterministic_and_covers_kinds():
    a, b = make_case(TEXT, seed=5), make_case(TEXT, seed=5)
    assert a.damaged == b.damaged
    assert {it.kind for it in make_case(TEXT, seed=5, rate=0.2).items} >= {"misread", "run_together"}
    assert set(KINDS) >= {it.kind for it in a.items}


def test_protected_items_are_never_damaged():
    case = make_case(TEXT, seed=7, rate=0.3)
    for p in case.protected:
        assert p in case.damaged
