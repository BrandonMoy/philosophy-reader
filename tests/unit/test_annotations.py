"""Annotations in model output are resolved to offsets and ids (specs/003 T005; data-model RenderingAnnotation)."""

from philreader.render.alignment import ChunkContext, SourceSentenceRef, validate_rendering

SOURCE = "Dasein wiH colo the world. It exists."
CTX = ChunkContext("ch1", "c1.1", SOURCE, [SourceSentenceRef("sid1", "s1.1", 0, 26),
                                           SourceSentenceRef("sid2", "s1.2", 27, 37)])
GLOSSARY = {"g1": {"entry_id": "e1", "version_id": "v1", "origin": "ai", "term": "world", "rendered_as": "world",
                   "surface_forms": ["world"], "kind": "special_sense"}}


def output(**extra):
    return {"chunk": "c1.1", "sentences": [
        {"id": "r1", "text": "Dasein will colo the world.", "covers": ["s1.1"]},
        {"id": "r2", "text": "It exists.", "covers": ["s1.2"]}], "terms": [], **extra}


def ann(rid="r1", rendered="colo", sid="s1.1", source="colo", **extra):
    return {"rendered_sentence": rid, "rendered": rendered, "source_sentence": sid, "source": source, **extra}


def by_kind(res, kind):
    return [a for a in res.annotations if a["kind"] == kind]


def test_annotations_resolve_to_offsets_and_entry_ids():
    res = validate_rendering(CTX, GLOSSARY, output(
        glosses=[ann(gloss="Latin: I inhabit")],
        readings=[ann(rendered="will", source="wiH", read_as="will")],
        ambiguities=[ann(rendered="the world", source="the world", note="this can mean all things or one's own")],
        ordinary_sense=["g1"], not_foreign=["colo"]))
    assert res.ok, res.errors
    gloss = by_kind(res, "gloss")[0]
    assert (gloss["sentence_index"], gloss["r_start"], gloss["r_end"]) == (0, 12, 16)
    assert gloss["source_sentence_id"] == "sid1" and gloss["word"] == "colo" and gloss["gloss"] == "Latin: I inhabit"
    reading = by_kind(res, "reading")[0]
    assert reading["word"] == "wiH" and reading["gloss"] == "will" and reading["r_start"] == 7
    assert by_kind(res, "ambiguity")[0]["gloss"].startswith("this can mean")
    ordinary = by_kind(res, "ordinary_sense")[0]
    assert ordinary["entry_id"] == "e1" and ordinary["entry_version_id"] == "v1"
    assert by_kind(res, "not_foreign")[0]["word"] == "colo"
    assert res.unplaced == []


def test_bad_annotations_are_dropped_without_failing_alignment():
    res = validate_rendering(CTX, GLOSSARY, output(
        glosses=[ann(rendered="nowhere", gloss="x"), ann(gloss="y" * 201), ann(source="absent", gloss="z")],
        ambiguities=[ann(sid="s9.9", note="n")],
        ordinary_sense=["g7"], not_foreign=[3]))
    assert res.ok, res.errors
    assert res.annotations == [] and res.unplaced == []


def test_a_dropped_reading_is_returned_as_unplaced():
    res = validate_rendering(CTX, GLOSSARY, output(
        readings=[ann(source="ofthe", read_as="of the"), ann(rendered="missing", source="wiH", read_as="will")]))
    assert res.ok
    assert by_kind(res, "reading") == []
    assert [u["source"] for u in res.unplaced] == ["ofthe", "wiH"]
    assert res.unplaced[1]["source_sentence_id"] == "sid1"


def test_output_without_the_arrays_still_validates():
    res = validate_rendering(CTX, GLOSSARY, output())
    assert res.ok and res.annotations == [] and res.unplaced == []


def test_declared_ordinary_sense_lifts_the_verbatim_requirement():
    glossary = {"g1": {**GLOSSARY["g1"], "origin": "user"}}
    out = output()
    out["sentences"][0]["text"] = "Dasein will colo the earth."
    assert not validate_rendering(CTX, glossary, out).ok
    assert validate_rendering(CTX, glossary, {**out, "ordinary_sense": ["g1"]}).ok
