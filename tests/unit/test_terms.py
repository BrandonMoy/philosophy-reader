"""Term matching and validator rules 5-6 (research R10, FR-011, FR-016, SC-004)."""

from philreader.render.alignment import ChunkContext, SourceSentenceRef, validate_rendering
from philreader.render.terms import select_relevant, surface_form_occurs

BLOCK = "Dasein is an entity. Its being is an issue for Dasein's own being."
CTX = ChunkContext(chunk_id="c", label="c1.1", block_text=BLOCK,
                   sentences=[SourceSentenceRef("A", "s1.1", 0, 20), SourceSentenceRef("B", "s1.2", 21, 66)],
                   surrounding_text=BLOCK)

DASEIN = {"entry_id": "E1", "version_id": "V1", "origin": "ai", "term": "Dasein", "rendered_as": "Dasein",
          "surface_forms": ["Dasein", "Dasein's"], "key": "dasein", "gloss": "g"}
BEING_USER = {"entry_id": "E2", "version_id": "V2", "origin": "user", "term": "being", "rendered_as": "Being",
              "surface_forms": ["being"], "key": "being", "gloss": "g"}


def out(sentences, terms):
    return {"chunk": "c1.1", "sentences": sentences, "terms": terms}


S = [{"id": "r1", "text": "Dasein is an entity.", "covers": ["s1.1"]},
     {"id": "r2", "text": "Its Being matters to Dasein itself.", "covers": ["s1.2"]}]


def test_surface_form_matching_whole_words():
    assert surface_form_occurs("Dasein", "Dasein's own")
    assert surface_form_occurs("being", "its being is")
    assert not surface_form_occurs("being", "wellbeing matters")
    assert not surface_form_occurs("being", "Being")  # exact spelling only


def test_select_relevant_by_chunk_and_preceding():
    entries = [DASEIN, BEING_USER, {**DASEIN, "entry_id": "E3", "surface_forms": ["Zuhandenheit"], "key": "z"}]
    rel = select_relevant(entries, ["Something about being.", "Dasein again."])
    assert [e["entry_id"] for e in rel] == ["E1", "E2"]
    assert select_relevant(entries, ["nothing relevant"]) == []


def test_valid_term_occurrences_resolve_offsets():
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r1", "rendered": "Dasein", "source_sentence": "s1.1", "source": "Dasein"},
        {"entry": "g1", "rendered_sentence": "r2", "rendered": "Dasein", "source_sentence": "s1.2", "source": "Dasein's"},
    ]))
    assert r.ok, r.errors
    t0, t1 = r.terms
    assert (t0["entry_id"], t0["entry_version_id"], t0["sentence_index"]) == ("E1", "V1", 0)
    assert (t0["r_start"], t0["r_end"], t0["s_start"], t0["s_end"]) == (0, 6, 0, 6)
    assert t0["source_sentence_id"] == "A"
    assert S[1]["text"][t1["r_start"]:t1["r_end"]] == "Dasein"
    assert BLOCK[t1["s_start"]:t1["s_end"]] == "Dasein's"
    assert t1["source_sentence_id"] == "B"


def test_unknown_entry_rejected():
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g9", "rendered_sentence": "r1", "rendered": "Dasein", "source_sentence": "s1.1", "source": "Dasein"}]))
    assert not r.ok and any("g9" in e for e in r.errors)


def test_rendered_string_must_occur():
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r1", "rendered": "Being-there", "source_sentence": "s1.1",
         "source": "Dasein"}]))
    assert not r.ok and any("Being-there" in e for e in r.errors)


def test_source_string_must_match_code_point_exactly():
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r1", "rendered": "Dasein", "source_sentence": "s1.1", "source": "dasein"}]))
    assert not r.ok and any("dasein" in e and "s1.1" in e for e in r.errors)
    # A visually similar but different code point fails too.
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r2", "rendered": "Dasein", "source_sentence": "s1.2",
         "source": "Dasein’s"}]))
    assert not r.ok


def test_source_sentence_must_be_aligned():
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r1", "rendered": "Dasein", "source_sentence": "s1.2",
         "source": "Dasein's"}]))
    assert not r.ok and any("not aligned" in e for e in r.errors)


def test_unknown_rendered_or_source_sentence_rejected():
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r7", "rendered": "Dasein", "source_sentence": "s1.1", "source": "Dasein"}]))
    assert not r.ok
    r = validate_rendering(CTX, {"g1": DASEIN}, out(S, [
        {"entry": "g1", "rendered_sentence": "r1", "rendered": "Dasein", "source_sentence": "s9.9", "source": "Dasein"}]))
    assert not r.ok


def test_rule6_user_rendered_as_required_when_form_occurs():
    sentences = [{"id": "r1", "text": "Dasein is an entity.", "covers": ["s1.1"]},
                 {"id": "r2", "text": "Its existence matters to Dasein itself.", "covers": ["s1.2"]}]
    r = validate_rendering(CTX, {"g1": DASEIN, "g2": BEING_USER}, out(sentences, []))
    assert not r.ok
    assert any("Being" in e and "user" in e.lower() for e in r.errors)
    r = validate_rendering(CTX, {"g1": DASEIN, "g2": BEING_USER}, out(S, []))
    assert r.ok, r.errors


def test_rule6_not_applied_to_ai_entries_or_absent_forms():
    sentences = [{"id": "r1", "text": "It is an entity.", "covers": ["s1.1"]},
                 {"id": "r2", "text": "Its existence matters to it.", "covers": ["s1.2"]}]
    absent_user = {**BEING_USER, "surface_forms": ["Zuhandenheit"]}
    r = validate_rendering(CTX, {"g1": DASEIN, "g2": absent_user}, out(sentences, []))
    assert r.ok, r.errors
