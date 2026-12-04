"""Alignment validator, rules 1-4 (research R10, FR-014)."""

from philreader.render.alignment import ChunkContext, SourceSentenceRef, validate_batch, validate_rendering

BLOCK = "First claim is made. Second claim follows. Third claim ends it."


def ctx(label="c2.1", ids=("a", "b", "c")):
    spans = [(0, 20), (21, 42), (43, 63)]
    return ChunkContext(
        chunk_id="chunk-" + label, label=label, block_text=BLOCK,
        sentences=[SourceSentenceRef(id=i, label=f"s2.{n + 1}", start=s, end=e)
                   for n, (i, (s, e)) in enumerate(zip(ids, spans))],
    )


def out(sentences, chunk="c2.1", terms=None):
    return {"chunk": chunk, "sentences": sentences, "terms": terms or []}


def test_valid_one_to_one():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "A first claim.", "covers": ["s2.1"]},
        {"id": "r2", "text": "A second claim.", "covers": ["s2.2"]},
        {"id": "r3", "text": "A third claim.", "covers": ["s2.3"]},
    ]))
    assert r.ok, r.errors
    assert [s["covers"] for s in r.sentences] == [["a"], ["b"], ["c"]]
    assert r.text == "A first claim. A second claim. A third claim."


def test_reordering_and_many_to_many_accepted():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "Last and first together.", "covers": ["s2.3", "s2.1"]},
        {"id": "r2", "text": "The second.", "covers": ["s2.2"]},
        {"id": "r3", "text": "The second again, and the first.", "covers": ["s2.2", "s2.1"]},
    ]))
    assert r.ok, r.errors
    assert r.sentences[0]["covers"] == ["c", "a"]


def test_empty_text_rejected():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "   ", "covers": ["s2.1"]},
        {"id": "r2", "text": "Rest.", "covers": ["s2.2", "s2.3"]},
    ]))
    assert not r.ok
    assert any("empty" in e for e in r.errors)


def test_empty_covers_rejected():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "Something.", "covers": []},
        {"id": "r2", "text": "Rest.", "covers": ["s2.1", "s2.2", "s2.3"]},
    ]))
    assert not r.ok
    assert any("covers no source sentence" in e for e in r.errors)


def test_cover_from_other_chunk_rejected():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "All.", "covers": ["s2.1", "s2.2", "s2.3", "s3.1"]},
    ]))
    assert not r.ok
    assert any("s3.1" in e and "not in this chunk" in e for e in r.errors)


def test_uncovered_source_sentence_rejected():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "One.", "covers": ["s2.1"]},
        {"id": "r2", "text": "Two.", "covers": ["s2.2"]},
    ]))
    assert not r.ok
    assert any("s2.3" in e and "not covered" in e for e in r.errors)


def test_duplicate_rendered_ids_rejected():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": "One.", "covers": ["s2.1"]},
        {"id": "r1", "text": "Two and three.", "covers": ["s2.2", "s2.3"]},
    ]))
    assert not r.ok
    assert any("duplicate" in e for e in r.errors)


def test_no_sentences_rejected():
    r = validate_rendering(ctx(), {}, out([]))
    assert not r.ok


def test_text_is_single_space_join():
    r = validate_rendering(ctx(), {}, out([
        {"id": "r1", "text": " One. ", "covers": ["s2.1"]},
        {"id": "r2", "text": "Two\nand three.", "covers": ["s2.2", "s2.3"]},
    ]))
    assert r.ok
    assert r.text == "One. Two\nand three."
    assert [s["text"] for s in r.sentences] == ["One.", "Two\nand three."]


def test_batch_checks_chunk_labels():
    c1, c2 = ctx("c2.1"), ctx("c3.1", ids=("d", "e", "f"))
    good = lambda label: out([{"id": "r1", "text": "All.", "covers": [s.label for s in c1.sentences]}], chunk=label)
    res, errors = validate_batch([c1, c2], {}, {"chunks": [good("c2.1")]})
    assert res["c2.1"].ok
    assert not res["c3.1"].ok and any("missing" in e for e in res["c3.1"].errors)
    res, errors = validate_batch([c1], {}, {"chunks": [good("c2.1"), good("c9.9")]})
    assert any("c9.9" in e for e in errors)
    res, errors = validate_batch([c1], {}, {"chunks": [good("c2.1"), good("c2.1")]})
    assert not res["c2.1"].ok
    res, errors = validate_batch([c1], {}, {"nonsense": True})
    assert not res["c2.1"].ok
