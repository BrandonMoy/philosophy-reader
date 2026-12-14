"""Effective text and offset map (spec 002 research R2, R8; data-model.md Correction.*)."""

import pytest

from philreader.repair.effective import InForce, apply_corrections


def fix(start, end, replacement, kind="misread", status="applied"):
    return InForce(orig_start=start, orig_end=end, replacement=replacement, correction_id=None,
                   kind=kind, status=status, original="", confidence="confident")


def test_applies_corrections_left_to_right():
    original = "The wiH of the hurnan."
    applied = apply_corrections(original, [fix(4, 7, "will"), fix(15, 21, "human")])
    assert applied.text == "The will of the human."
    assert original == "The wiH of the hurnan."  # input is never touched


def test_run_together_split_is_longer_and_offsets_map_both_ways():
    original = "It is itselfunderstandingly done."
    start = original.index("itselfunderstandingly")
    end = start + len("itselfunderstandingly")
    applied = apply_corrections(original, [fix(start, end, "itself understandingly", kind="run_together")])
    assert applied.text == "It is itself understandingly done."
    m = applied.offset_map
    # Before the change nothing moves; after it offsets shift by one character.
    assert m.to_effective(start) == start and m.to_original(start) == start
    assert m.to_effective(end) == end + 1
    assert m.to_original(end + 1) == end
    assert m.to_effective(len(original)) == len(original) + 1
    # Inside a changed span: start maps to the span start, end to the span end.
    assert m.to_effective(start + 3) == start
    assert m.to_effective(start + 3, end=True) == end + 1


def test_shorter_replacement_shifts_left():
    original = "Dasein is wor ld here."
    applied = apply_corrections(original, [fix(10, 16, "world", kind="split_word")])
    assert applied.text == "Dasein is world here."
    assert applied.offset_map.to_effective(17) == 16
    assert applied.offset_map.to_original(16) == 17


def test_no_corrections_is_identity():
    applied = apply_corrections("Plain text.", [])
    assert applied.text == "Plain text." and applied.offset_map.to_effective(5) == 5


def test_overlapping_corrections_are_rejected():
    with pytest.raises(ValueError, match="overlap"):
        apply_corrections("abcdefgh", [fix(1, 4, "X"), fix(3, 6, "Y")])


def test_out_of_range_correction_is_rejected():
    with pytest.raises(ValueError, match="range"):
        apply_corrections("abc", [fix(2, 9, "X")])


# --- database-backed ----------------------------------------------------------------------------

def _setup(db, text, sentences=None):
    from tests.unit.helpers import seed_block, seed_minimal

    ids = seed_minimal(db)
    blk = seed_block(db, ids, text, sentences=sentences)
    return ids, blk


def _run(db, ids):
    from philreader.db.repo import corrections as repo

    return repo.insert_run(db, document_id=ids["document_id"], pages=[0], estimate={}, confirmed_at="2026-12-13T00:00:00Z")


def test_effective_block_uses_in_force_corrections_only(db):
    from philreader.db.repo import corrections as repo
    from philreader.repair.effective import effective_block

    text = "The wiH of the hurnan."
    ids, blk = _setup(db, text)
    run = _run(db, ids)
    sid = blk["sentence_ids"][0]
    repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=sid, orig_start=4, orig_end=7,
                           original="wiH", replacement="will", kind="misread", confidence="confident")
    repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=sid, orig_start=15, orig_end=21,
                           original="hurnan", replacement=None, suggestion="human", kind="misread",
                           confidence="uncertain")
    eb = effective_block(db, blk["block_id"])
    assert eb.original == text
    assert eb.text == "The will of the hurnan."          # uncertain span stays as extracted
    assert [m.kind for m in eb.marks] == ["corrected", "uncertain"]
    assert eb.marks[0].original == "wiH" and (eb.marks[0].start, eb.marks[0].end) == (4, 8)


def test_rejecting_reverts_and_changes_the_chunk_hash(db):
    from philreader.db.repo import corrections as repo
    from philreader.repair.effective import effective_block, effective_chunk_hash, effective_chunk_text

    text = "The wiH of the man."
    ids, blk = _setup(db, text)
    run = _run(db, ids)
    cid = repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                                 orig_start=4, orig_end=7, original="wiH", replacement="will", kind="misread",
                                 confidence="confident")
    before = effective_chunk_hash(db, blk["chunk_id"])
    assert effective_chunk_text(db, blk["chunk_id"]) == "The will of the man."
    # Accepting an applied correction changes only its status, not the text.
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision="accept",
                         correction_id=cid)
    assert effective_chunk_hash(db, blk["chunk_id"]) == before
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision="reject",
                         correction_id=cid)
    assert effective_block(db, blk["block_id"]).text == text
    assert effective_chunk_hash(db, blk["chunk_id"]) != before


def test_chunk_text_slices_by_sentence_through_the_offset_map(db):
    from philreader.db.repo import corrections as repo
    from philreader.repair.effective import effective_chunk_text, effective_sentence_text

    text = "First wiH. Second sentence here."
    ids, blk = _setup(db, text, sentences=[(0, 10), (11, 32)])
    run = _run(db, ids)
    repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                           orig_start=6, orig_end=9, original="wiH", replacement="will", kind="misread",
                           confidence="confident")
    assert effective_chunk_text(db, blk["chunk_id"]) == "First will. Second sentence here."
    assert effective_sentence_text(db, blk["block_id"], 1) == "Second sentence here."
