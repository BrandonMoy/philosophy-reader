"""Repair groups and requests (specs/002-source-repair research R6)."""

import json

from philreader.render.cache import request_hash
from philreader.repair.groups import build_groups
from philreader.repair.request import build_repair_request, group_text
from philreader.repair.validator import GBlock, GSentence


def blk(i, words, unit="u1", pages=(0,), first=None, kind="paragraph"):
    text = " ".join(f"w{i}x{k}" for k in range(words)) + "."
    sents = [GSentence(f"sid{i}", f"s{i + 1}.1", 0, len(text))]
    return {"unit_id": unit, "unit_title": "Unit", "block_id": f"b{i}", "seq": i, "kind": kind, "text": text,
            "sentences": sents, "first_page": pages[0] if first is None else first, "pages": set(pages), "fixed": []}


def test_groups_hold_consecutive_damaged_blocks_up_to_the_word_limit():
    blocks = [blk(i, 400, pages=(i,)) for i in range(6)]
    groups = build_groups(blocks, {0, 1, 2, 3, 4, 5}, max_words=1500)
    assert [len(g.blocks) for g in groups] == [3, 3]
    assert all(g.words <= 1500 for g in groups)


def test_only_blocks_on_chosen_pages_and_never_across_units_or_gaps():
    blocks = [blk(0, 50, pages=(0,)), blk(1, 50, pages=(1,)), blk(2, 50, pages=(2,)),
              blk(3, 50, unit="u2", pages=(2,)), blk(4, 50, pages=(2,), kind="heading")]
    groups = build_groups(blocks, {0, 2})
    assert [[b.block_id for b in g.blocks] for g in groups] == [["b0"], ["b2"], ["b3"]]
    assert build_groups(blocks, {9}) == []


def test_block_spanning_pages_is_included_for_either_page():
    blocks = [blk(0, 50, pages=(3, 4))]
    assert len(build_groups(blocks, {4})) == 1 and len(build_groups(blocks, {3})) == 1


def test_request_is_text_only_with_sentence_labels_and_protected_terms(profile):
    groups = build_groups([blk(0, 10), blk(1, 10)], {0})
    req = build_repair_request(profile, "claude-sonnet-5-5", groups[0], title="Sein und Zeit",
                               protected={"colo", "w0x1"}, glossary_terms=["Dasein"])
    assert req.purpose == "repair" and req.prompt_id == "repair" and req.output_schema
    content = req.messages[0]["content"]
    assert [c["type"] for c in content] == ["text"]
    text = content[0]["text"]
    assert "[s1.1] w0x0" in text
    listed = text.split("<text>")[0]
    assert "Dasein" in listed and "w0x1" in listed and "colo" not in listed.split("never change these):")[1]
    assert "image" not in json.dumps(req.messages).lower().replace("images", "")
    assert req.prompt_version and req.meta["kind"] == "repair"
    assert group_text(groups[0]).startswith("[p1]\n[s1.1]")


def test_identical_groups_have_identical_request_hashes(profile):
    mk = lambda: build_repair_request(profile, "claude-sonnet-5-5", build_groups([blk(0, 10)], {0})[0],
                                      title="T", protected=set(), glossary_terms=[])
    assert request_hash(mk()) == request_hash(mk())
    other = build_repair_request(profile, "claude-sonnet-5-5", build_groups([blk(0, 11)], {0})[0],
                                 title="T", protected=set(), glossary_terms=[])
    assert request_hash(other) != request_hash(mk())
