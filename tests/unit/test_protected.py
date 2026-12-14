"""Shared protected-token extraction (specs/003 research R4; plan "Shared protected-token module")."""

from philreader.glossary.protected import extract


def words(spans):
    return [s.text for s in spans]


def entry(term, *forms, rendered_as=None):
    return {"term": term, "surface_forms": list(forms) or [term], "rendered_as": rendered_as or term}


def test_glossary_forms_include_inflections_and_multiword_terms():
    text = "The existentiales belong to Dasein, and so does its potentiality for Being."
    got = extract(text, [entry("existentiale", "existentiale", "existentiales"), entry("potentiality for Being")])
    assert words(got.glossary_forms) == ["existentiales", "potentiality for Being"]
    s = got.glossary_forms[0]
    assert text[s.start:s.end] == "existentiales"


def test_hyphenated_coinages():
    got = extract("A well-known account of Being-in-the-world and present-at-hand things, near Being-alongside.")
    assert words(got.hyphenated_coinages) == ["Being-in-the-world", "present-at-hand", "Being-alongside"]


def test_hyphenated_glossary_form_is_a_coinage():
    got = extract("It is a self-relation of a sort.", [entry("self-relation")])
    assert words(got.hyphenated_coinages) == ["self-relation"]


def test_capitalized_terms_skip_sentence_starts_and_the_pronoun_i():
    got = extract('The question of Being is old. We ask it, and I ask it. "Truth" matters to Dasein: Nothing else does.')
    assert words(got.capitalized_terms) == ["Being", "Dasein"]


def test_bracketed_and_non_latin_words():
    got = extract("Being-in [In-sein] names what the Greeks called λόγος and nothing more [1].")
    assert words(got.bracketed) == ["In-sein"]
    assert words(got.non_latin) == ["λόγος"]


def test_words_in_an_uncertain_span_are_excluded():
    text = "We call it Dasein and the Thing."
    start = text.index("Dasein")
    got = extract(text, [entry("Dasein")], uncertain=[(start + 2, start + 4)])
    assert words(got.glossary_forms) == []
    assert words(got.capitalized_terms) == ["Thing"]
