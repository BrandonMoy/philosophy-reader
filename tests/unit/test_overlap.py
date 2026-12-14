"""Trigram overlap, waiver, and length ratio (specs/003 research R1, T016)."""

import json

import pytest

from philreader.checks.overlap import measure
from tests.conftest import FIXTURES

CASES = json.loads((FIXTURES / "checks" / "neighbours.json").read_text(encoding="utf-8"))["cases"]
TEN = "alpha bravo charlie delta echo foxtrot golf hotel india juliett kilo lima mike november"


def test_share_of_rendering_trigrams_found_in_the_source():
    # 12 rendering words -> 10 trigrams; the first 7 words are copied -> 5 trigrams found.
    got = measure("Alpha, bravo charlie delta echo foxtrot golf; one two three four five.", TEN, TEN)
    assert got["overlap"] == pytest.approx(0.5) and got["waiver"] is None
    assert got["copied"] == ["alpha bravo charlie delta echo foxtrot golf"]


def test_the_threshold_is_exclusive():
    from philreader.checks.feedback import flags_for, quality_record

    assert flags_for(quality_record(overlap=0.70)) == []
    assert flags_for(quality_record(overlap=0.7001)) == ["too_close"]


def test_a_protected_term_is_one_token():
    source = "one two three potentiality for Being four five six seven eight nine ten eleven twelve"
    rendering = "zz yy potentiality for Being xx ww"
    assert measure(rendering, source, source)["overlap"] == pytest.approx(0.2)  # "for Being" is three words
    entry = {"term": "potentiality for Being", "surface_forms": ["potentiality for Being"],
             "rendered_as": "potentiality for Being"}
    assert measure(rendering, source, source, [entry])["overlap"] == 0.0
    assert measure("three potentiality for Being four xx", source, source, [entry])["overlap"] == pytest.approx(0.5)


def test_a_split_row_is_compared_with_the_whole_paragraph():
    row = "one two three four five six seven."
    paragraph = row + " " + TEN
    got = measure(TEN, paragraph, row)
    assert got["overlap"] == 1.0
    assert got["length_ratio"] == pytest.approx(2.0)


def test_waivers():
    short = "It begins with experience."
    assert measure(short, short, short)["waiver"] == "very_short"
    assert measure(short, short, short)["overlap"] is None
    names = ("We read Being-in-the-world, Being-alongside, Being-with, Dasein and the Thing, "
             "the so called “readiness to hand of it all” today.")
    got = measure(names, names, names)
    assert got["waiver"] == "mostly_protected" and got["overlap"] is None


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_labelled_pairs(case):
    got = measure(case["rendering"], case["source"], case["source"])
    assert got["waiver"] is None
    assert (got["overlap"] > 0.70) == ("too_close" in case["flags"]), got["overlap"]
