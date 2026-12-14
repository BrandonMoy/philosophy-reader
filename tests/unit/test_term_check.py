"""Silent substitution of protected terms (specs/003 research R4, FR-006, FR-007, T045)."""

import json

import pytest

from philreader.checks.terms import check, load_confusables
from tests.conftest import FIXTURES, ROOT

CONFUSABLES = load_confusables(ROOT / "profiles" / "philosophy" / "confusables.yaml")
CASES = json.loads((FIXTURES / "checks" / "neighbours.json").read_text(encoding="utf-8"))["cases"]


def run(source, rendering, entries=(), heading=False, uncertain=(), ordinary=()):
    sources = source if isinstance(source, list) else [source]
    rendered = rendering if isinstance(rendering, list) else [rendering]
    return check(sentences=[(f"s{i}", t, list(uncertain)) for i, t in enumerate(sources)],
                 rendered=[{"text": t, "covers": [f"s{i}"]} for i, t in enumerate(rendered)],
                 entries=list(entries), confusables=CONFUSABLES, heading=heading, ordinary=set(ordinary))


def entry(term, *forms, **extra):
    return {"entry_id": term, "term": term, "rendered_as": term, "surface_forms": list(forms) or [term],
            "kind": "term", "confusable_with": [], **extra}


@pytest.mark.parametrize("source,rendering", [
    ("the phenomenal content", "the phenomenological content"),
    ("an ontical question", "an ontological question"),
    ("an existential account", "an existentiell account"),
    ("a categorial form", "a categorical form"),
    ("we ask about Being here", "we ask about being here"),
    ("it is primordially given", "it is originally given"),
    ("the phenomenological method", "the phenomenal method"),
])
def test_every_built_in_pair_is_caught(source, rendering):
    got = run(source, rendering)
    assert got, (source, rendering)
    assert got[0]["source_sentence_id"] == "s0"


def test_a_reader_added_pair():
    care = entry("care", confusable_with=["concern"])
    assert run("Its care is basic.", "Its concern is basic.", [care])
    assert run("Its care is basic.", "Its care is fundamental.", [care]) == []


def test_a_coinage_with_a_lowercased_capital():
    got = run("This is Being-present-at-hand.", "This is being present-at-hand.")
    assert got and got[0]["expected"] == "Being-present-at-hand"


def test_a_swap_is_caught_when_the_passage_uses_both():
    got = run(["We mean Being.", "We also mean some being."], ["We mean being.", "We also mean some being."])
    assert [v["source_sentence_id"] for v in got] == ["s0"]


def test_sentence_initial_capitals_are_allowed():
    assert run("Its existential makeup.", "Existential makeup belongs to it.", [entry("existential")]) == []
    assert run("The being of it.", "Being so, it lasts.") == []


def test_inflections_and_missing_forms():
    e = entry("existentiale", "existentiale", "existentiales")
    assert run("These existentiales matter.", "These existentiales count.", [e]) == []
    got = run("These existentiales matter.", "These structures count.", [e])
    assert got == [{"rule": "missing", "expected": "existentiales", "found": None, "source_sentence_id": "s0"}]


def test_headings_keep_glossary_terms_but_not_title_case():
    assert run("The Theme of Our Analytic", "What our analytic is about", heading=True) == []
    assert run("The Theme of Dasein", "What it is about", [entry("Dasein")], heading=True)


def test_an_unmarked_title_line_is_recognised():
    from philreader.checks.terms import is_title_line

    assert is_title_line("I. Of the difference between Pure and Empirical Knowledge")
    assert not is_title_line("We ask about Being and Time here.")
    assert not is_title_line("and so the matter of Dasein rests")


def test_ordinary_sense_and_uncertain_spans_are_exempt():
    world = entry("world", kind="special_sense")
    assert run("The world is wide.", "The earth is wide.", [world], ordinary=["world"]) == []
    source = "we meet Dasein here"
    assert run(source, "we meet it here", uncertain=[(8, 14)]) == []


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_labelled_pairs(case):
    got = run(case["source"], case["rendering"])
    assert bool(got) == ("term_changed" in case["flags"]), got
