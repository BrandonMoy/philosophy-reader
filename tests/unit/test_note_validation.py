"""Notes and the paragraph role in model output (specs/004 T005; research R1, R2)."""

from philreader.render.alignment import ChunkContext, SourceSentenceRef, validate_rendering

SOURCE = "Dasein colo the world. It exists."
CTX = ChunkContext("ch1", "c1.1", SOURCE, [SourceSentenceRef("sid1", "s1.1", 0, 22),
                                           SourceSentenceRef("sid2", "s1.2", 23, 33)])


def output(**extra):
    return {"chunk": "c1.1", "sentences": [
        {"id": "r1", "text": "Dasein inhabits the world.", "covers": ["s1.1"]},
        {"id": "r2", "text": "It exists.", "covers": ["s1.2"]}], "terms": [], **extra}


def note(kind="term_sense", sid="s1.1", source="world", text="Here: a place one is at home in.", **extra):
    return {"kind": kind, "source_sentence": sid, "source": source, "text": text, "disputed": False,
            "ref_hint": "", **extra}


def test_a_note_resolves_to_offsets_of_its_quote():
    res = validate_rendering(CTX, {}, output(
        notes=[note(), note("cross_reference", "s1.2", "exists", ref_hint="§15"),
               note("etymology", "s1.1", "colo", disputed=True)],
        role_in_paragraph="States where Dasein is."))
    assert res.ok, res.errors
    first, second, third = res.notes
    assert (first["kind"], first["source_sentence_id"]) == ("term_sense", "sid1")
    assert SOURCE[first["char_start"]:first["char_end"]] == "world"
    assert first["ref_hint"] is None and first["disputed"] is False
    assert (second["ref_hint"], SOURCE[second["char_start"]:second["char_end"]]) == ("§15", "exists")
    assert third["disputed"] is True
    assert res.role == "States where Dasein is." and res.dropped_notes == 0


def test_offsets_are_in_original_coordinates_on_corrected_text():
    class Map:  # the corrected text has two characters more before offset 7
        def to_original(self, offset, end=False):
            return offset - 2 if offset > 7 else offset

    ctx = ChunkContext("ch1", "c1.1", "Dasein wwcolo.", [SourceSentenceRef("sid1", "s1.1", 0, 14)],
                       offset_map=Map())
    res = validate_rendering(ctx, {}, {"chunk": "c1.1", "terms": [], "sentences": [
        {"id": "r1", "text": "Dasein colo.", "covers": ["s1.1"]}], "notes": [note(source="colo")]})
    assert res.ok, res.errors
    assert (res.notes[0]["char_start"], res.notes[0]["char_end"]) == (7, 11)


def test_bad_notes_are_dropped_and_counted_without_failing_alignment():
    res = validate_rendering(CTX, {}, output(notes=[
        note(sid="s9.9"), note(source="absent"), note(sid="s1.2", source="world"), note(text=" "),
        note(text="x" * 301), note(kind="opinion"), "junk", note()]))
    assert res.ok, res.errors
    assert len(res.notes) == 1 and res.dropped_notes == 7


def test_ref_hint_is_kept_only_for_cross_references():
    res = validate_rendering(CTX, {}, output(notes=[note(ref_hint="§1"), note("cross_reference", ref_hint="y" * 101)]))
    assert [n["ref_hint"] for n in res.notes] == [None, None]


def test_role_is_trimmed_and_limited():
    assert validate_rendering(CTX, {}, output(role_in_paragraph="  a  ")).role == "a"
    assert len(validate_rendering(CTX, {}, output(role_in_paragraph="y" * 500)).role) == 400
    assert validate_rendering(CTX, {}, output(role_in_paragraph="")).role == ""


def test_output_without_the_fields_still_validates():
    res = validate_rendering(CTX, {}, output())
    assert res.ok and res.notes == [] and res.role is None and res.dropped_notes == 0
