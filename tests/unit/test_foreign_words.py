"""Foreign-word candidates (specs/003 research R10, FR-003, T031)."""

from philreader.checks.foreign import candidates


def found(text, italics=(), entries=()):
    return [c["word"] for c in candidates([("s1", text)], list(italics), list(entries))]


def test_the_twelfth_section_words_are_found():
    got = found("The Latin colo and habito and diligo, and the German innan and bei, are named here.")
    assert got == ["colo", "habito", "diligo", "innan", "bei"]


def test_brackets_italics_script_and_glossary_entries():
    assert found("Being-in [In-sein] is what we mean.") == ["In-sein"]
    assert found("It is a posteriori, we say.", italics=["a posteriori"]) == ["a posteriori"]
    assert found("The Greeks said λόγος here.") == ["λόγος"]
    entry = {"term": "an", "kind": "foreign", "surface_forms": ["an"], "rendered_as": "an"}
    assert found("The word an is old.", entries=[entry]) == ["an"]


def test_noise_is_left_out():
    assert found("We walked with Descartes and Heidegger through Freiburg.") == []
    assert found("A note [1] and a date 1927, [unclear] and [sic].") == []
    assert found("The phrase [one two three four five six] is long.") == []
    assert found("The word wiH and Dasein2 are damage, not foreign.") == []
    assert found("A well-known, present-at-hand thing isn't foreign, nor is the world's end.") == []


def test_a_glossary_term_is_not_a_foreign_word():
    entry = {"term": "existentiale", "kind": "term", "surface_forms": ["existentiale"], "rendered_as": "existentiale"}
    assert found("This existentiale belongs to it.", entries=[entry]) == []
