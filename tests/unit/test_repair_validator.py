"""Repair proposal validator (specs/002-source-repair research R6, FR-009, FR-011, FR-012)."""

from philreader.repair.validator import GBlock, GSentence, validate

TEXT = ("The wiH of the hurnan is free. A kind of itselfunderstandingly speaks here. "
        "We say [In-sein] and colo and diligo and Being-present-at-hand-along-with often. "
        "The wiH and the wiH again.")


def block(text=TEXT, fixed=None, page=0):
    sents, pos = [], 0
    for i, part in enumerate(text.replace(". ", ".|").split("|"), 1):
        sents.append(GSentence(f"sid{i}", f"s1.{i}", pos, pos + len(part)))
        pos += len(part) + 1
    return GBlock("b1", text, sents, page, fixed or [])


def prop(sentence, original, replacement=None, kind="misread", confidence="confident", **extra):
    return dict(sentence=sentence, original=original, replacement=replacement, kind=kind, confidence=confidence, **extra)


def run(proposals, protected=None, blocks=None, **kw):
    blocks = blocks or [block()]
    return validate(blocks, proposals, protected=protected or set(), **kw)


def test_confident_fix_is_located_exactly_once():
    res = run([prop("s1.1", "wiH", "will")])
    p = res.proposals[0]
    assert (p["confidence"], p["replacement"], p["original"]) == ("confident", "will", "wiH")
    assert TEXT[p["orig_start"]:p["orig_end"]] == "wiH" and p["sentence_id"] == "sid1"


def test_repeated_text_needs_occurrence_else_uncertain():
    res = run([prop("s1.4", "wiH", "will", occurrence=2)])
    p = res.proposals[0]
    assert p["confidence"] == "confident" and TEXT[p["orig_start"]:p["orig_end"]] == "wiH"
    assert p["orig_start"] > TEXT.index("The wiH and")
    res = run([prop("s1.4", "wiH", "will")])
    assert res.proposals[0]["confidence"] == "uncertain" and res.proposals[0]["suggestion"] == "will"
    assert "occurrence" in res.proposals[0]["note"]


def test_missing_text_unknown_sentence_and_cross_sentence_are_dropped():
    res = run([prop("s1.1", "zzz", "will"), prop("s9.9", "wiH", "will"), prop("s1.1", "free. A kind", "free, a kind")])
    assert res.proposals == [] and len(res.dropped) == 3


def test_protected_tokens_are_never_changed():
    protected = {"colo", "diligo", "dasein"}
    cases = [("s1.3", "In-sein", "In-Sein"), ("s1.3", "colo", "cola"), ("s1.3", "diligo", "dilig"),
             ("s1.3", "Being-present-at-hand-along-with", "Being present at hand along with")]
    res = run([prop(s, o, r) for s, o, r in cases], protected=protected)
    assert len(res.proposals) == 4
    for p in res.proposals:
        assert p["confidence"] == "uncertain" and p["replacement"] is None and p["note"] == "looked foreign or technical"
        assert p["suggestion"] is None


def test_greek_is_protected():
    b = block("The word ἀλήθεια is ale7heia here.")
    res = run([prop("s1.1", "ἀλήθεια", "aletheia")], blocks=[b])
    assert res.proposals[0]["confidence"] == "uncertain"


def test_edit_size_bound_per_kind():
    ok = run([prop("s1.1", "hurnan", "human")]).proposals[0]
    assert ok["confidence"] == "confident"
    big = run([prop("s1.1", "hurnan", "bureaucrat")]).proposals[0]
    assert big["confidence"] == "uncertain" and big["suggestion"] == "bureaucrat" and big["replacement"] is None


def test_run_together_differs_only_by_inserted_spaces():
    good = run([prop("s1.2", "itselfunderstandingly", "itself understandingly", kind="run_together")]).proposals[0]
    assert good["confidence"] == "confident"
    bad = run([prop("s1.2", "itselfunderstandingly", "self understanding", kind="run_together")]).proposals[0]
    assert bad["confidence"] == "uncertain"
    b = block("We saw the in to place and the wor ld.")
    split = run([prop("s1.1", "wor ld", "world", kind="split_word")], blocks=[b]).proposals[0]
    assert split["confidence"] == "confident"
    wrong = run([prop("s1.1", "wor ld", "wolds", kind="split_word")], blocks=[b]).proposals[0]
    assert wrong["confidence"] == "uncertain"


def test_replacement_must_be_plain_text():
    res = run([prop("s1.1", "hurnan", "<b>human</b>")]).proposals[0]
    assert res["confidence"] == "uncertain" and res["replacement"] is None and res["suggestion"] is None


def test_uncertain_proposal_keeps_its_suggestion_but_never_a_replacement():
    res = run([prop("s1.1", "hurnan", None, confidence="uncertain", suggestion="human", note="unclear")]).proposals[0]
    assert (res["confidence"], res["replacement"], res["suggestion"], res["note"]) == ("uncertain", None, "human", "unclear")


def test_page_over_the_change_limit_is_held_entirely():
    text = "wiH hurnan sorne lll frcc. " * 3
    b = block(text, page=4)
    props = [prop("s1.1", "wiH", "will"), prop("s1.1", "hurnan", "human"), prop("s1.1", "sorne", "some")]
    res = run(props, blocks=[b], max_page_change=0.15)
    assert res.held_pages == {4}
    assert all(p["held_for_review"] and p["note"] == "page over change limit" for p in res.proposals)
    assert all(p["replacement"] for p in res.proposals)          # kept for "apply anyway"
    assert res.counts()["held"] == 3
    ok = run(props, blocks=[b], max_page_change=0.9)
    assert ok.held_pages == set() and not any(p["held_for_review"] for p in ok.proposals)


def test_fix_across_a_page_break_or_footnote_offset_is_uncertain():
    b = block(fixed=[TEXT.index("hurnan") + 3])
    res = run([prop("s1.1", "hurnan", "human"), prop("s1.1", "wiH", "will")], blocks=[b])
    by = {p["original"]: p for p in res.proposals}
    assert by["hurnan"]["confidence"] == "uncertain" and "page break" in by["hurnan"]["note"]
    assert by["wiH"]["confidence"] == "confident"


def test_overlapping_proposals_keep_the_first():
    res = run([prop("s1.1", "hurnan", "human"), prop("s1.1", "hurnan", "humane")])
    assert len(res.proposals) == 1 and len(res.dropped) == 1
