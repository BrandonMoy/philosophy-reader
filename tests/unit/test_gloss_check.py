"""Missing glosses (specs/003 T028, T039; research R2, R3)."""

from philreader.checks.foreign import candidates
from philreader.checks.glosses import check, first_per_paragraph


def entry(term, *forms, kind="term", gloss="meaning", entry_id=None):
    return {"entry_id": entry_id or term, "version_id": "v-" + term, "term": term, "kind": kind, "gloss": gloss,
            "surface_forms": list(forms) or [term], "rendered_as": term}


def run(source, rendering, entries=(), attached=(), annotations=(), italics=()):
    sentences = [("s1", source)]
    return check(sentences=sentences, rendering=rendering, entries=list(entries), attached=set(attached),
                 annotations=list(annotations), candidates=candidates(sentences, list(italics), list(entries)))


def gloss(word):
    return {"kind": "gloss", "word": word, "gloss": "meaning"}


def test_a_term_needs_its_gloss_attached():
    got = run("Its facticity is primordial.", "Its facticity is basic.", [entry("facticity")])
    assert got["missing_glosses"] == [{"word": "facticity", "entry_id": "facticity", "source_sentence_id": "s1"}]
    assert run("Its facticity matters.", "Its facticity counts.", [entry("facticity")],
               attached=["facticity"])["missing_glosses"] == []


def test_inflected_forms_count_and_no_parenthetical_is_looked_for():
    e = entry("existentiale", "existentiale", "existentiales")
    got = run("These existentiales belong together.", "These existentiales (basic structures) fit.", [e])
    assert [m["word"] for m in got["missing_glosses"]] == ["existentiales"]


def test_an_entry_with_no_gloss_text_is_listed_not_missing():
    got = run("Its facticity matters.", "Its facticity counts.", [entry("facticity", gloss="")])
    assert got["missing_glosses"] == [] and got["unglossed_entries"] == ["facticity"]


def test_a_term_inside_a_longer_term_is_not_demanded_twice():
    both = [entry("Being"), entry("Being-in")]
    got = run("It is Being-in alone.", "It is only Being-in.", both, attached=["Being-in"])
    assert got["missing_glosses"] == []


def test_a_foreign_word_must_be_kept_and_glossed_or_declared():
    source = "The word colo means something."
    assert run(source, "The word colo has a sense.", annotations=[gloss("colo")])["missing_glosses"] == []
    assert run(source, "The word colo has a sense.")["missing_glosses"] == [
        {"word": "colo", "source_sentence_id": "s1"}]
    assert run(source, "That word has a sense.", annotations=[gloss("colo")])["missing_glosses"]
    declared = run(source, "That word has a sense.", annotations=[{"kind": "not_foreign", "word": "colo"}])
    assert declared["missing_glosses"] == [] and declared["not_foreign"] == ["colo"]


def test_a_glossary_foreign_word_cannot_be_declared_away():
    got = run("The word bei is small.", "The word bei is little.", [entry("bei", kind="foreign")],
              annotations=[{"kind": "not_foreign", "word": "bei"}])
    assert [m["word"] for m in got["missing_glosses"]] == ["bei"]


def test_a_reported_reading_is_not_also_a_foreign_word():
    got = run("It ofthe kind.", "It is of the kind.",
              annotations=[{"kind": "reading", "word": "ofthe", "gloss": "of the"}])
    assert got["missing_glosses"] == []


def test_special_sense_needs_a_gloss_or_a_declaration():
    world = entry("world", kind="special_sense")
    source = "Man has a world."
    assert [m["word"] for m in run(source, "Man has a world.", [world])["missing_glosses"]] == ["world"]
    assert run(source, "Man has a world.", [world], attached=["world"])["missing_glosses"] == []
    declared = run(source, "Man has a planet.", [world],
                   annotations=[{"kind": "ordinary_sense", "entry_id": "world"}])
    assert declared["missing_glosses"] == [] and declared["ordinary_sense"] == ["world"]


def test_only_the_first_gloss_per_paragraph_is_shown():
    seen: set[str] = set()
    a = [{"key": "entry:e1", "r_start": 0}, {"key": "entry:e1", "r_start": 9}, {"key": "word:colo", "r_start": 3}]
    b = [{"key": "entry:e1", "r_start": 0}, {"key": "word:bei", "r_start": 5}]
    assert [g["key"] for g in first_per_paragraph(a, seen)] == ["entry:e1", "word:colo"]
    assert [g["key"] for g in first_per_paragraph(b, seen)] == ["word:bei"]
