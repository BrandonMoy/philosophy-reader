"""Correction statuses, decisions, and the never-overwrite rule (spec 002 FR-010a, FR-018;
data-model.md "Status and in force")."""

import pytest

from philreader.db.repo import corrections as repo


def _setup(db, text="The wiH of the hurnan and ~~s?tution here."):
    from tests.unit.helpers import seed_block, seed_minimal

    ids = seed_minimal(db)
    blk = seed_block(db, ids, text)
    run = repo.insert_run(db, document_id=ids["document_id"], pages=[0], estimate={},
                          confirmed_at="2026-12-13T00:00:00Z")
    return ids, blk, run


def _confident(db, blk, run, start=4, end=7, original="wiH", replacement="will"):
    return repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                                  orig_start=start, orig_end=end, original=original, replacement=replacement,
                                  kind="misread", confidence="confident")


def _uncertain(db, blk, run, start=26, end=36, suggestion="substitution"):
    return repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                                  orig_start=start, orig_end=end, original="~~s?tution", replacement=None,
                                  suggestion=suggestion, kind="stray_symbol", confidence="uncertain")


def state(db, blk, start):
    return next(s for s in repo.span_states(db, blk["block_id"]) if s.orig_start == start)


def test_confident_correction_is_applied_and_in_force(db):
    _, blk, run = _setup(db)
    _confident(db, blk, run)
    s = state(db, blk, 4)
    assert (s.status, s.in_force, s.text_used) == ("applied", True, "will")


def test_uncertain_span_is_never_in_force_without_a_decision(db):
    _, blk, run = _setup(db)
    _uncertain(db, blk, run)
    s = state(db, blk, 26)
    assert (s.status, s.in_force, s.text_used) == ("uncertain", False, None)


@pytest.mark.parametrize("decision,replacement,author,status,in_force,used", [
    ("accept", None, "reader", "accepted", True, "will"),
    ("reject", None, "reader", "rejected", False, None),
    ("edit", "willing", "reader", "edited", True, "willing"),
])
def test_decisions_on_a_confident_correction(db, decision, replacement, author, status, in_force, used):
    _, blk, run = _setup(db)
    cid = _confident(db, blk, run)
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision=decision,
                         replacement=replacement, author=author, correction_id=cid)
    s = state(db, blk, 4)
    assert (s.status, s.in_force, s.text_used) == (status, in_force, used)


def test_uncertain_span_decisions(db):
    _, blk, run = _setup(db)
    cid = _uncertain(db, blk, run)
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=26, orig_end=36, decision="leave",
                         correction_id=cid)
    assert (state(db, blk, 26).status, state(db, blk, 26).in_force) == ("left", False)
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=26, orig_end=36, decision="accept",
                         replacement="substitution", author="ai_suggestion", correction_id=cid)
    s = state(db, blk, 26)
    assert (s.status, s.in_force, s.text_used) == ("accepted", True, "substitution")
    assert s.decision["author"] == "ai_suggestion"


def test_newest_decision_wins_and_history_is_kept(db):
    _, blk, run = _setup(db)
    cid = _confident(db, blk, run)
    for d in ("reject", "accept"):
        repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision=d, correction_id=cid)
    assert state(db, blk, 4).status == "accepted"
    assert db.one("SELECT COUNT(*) AS n FROM correction_decisions WHERE block_id = ?", (blk["block_id"],))["n"] == 2


def test_held_correction_is_not_in_force_until_accepted(db):
    _, blk, run = _setup(db)
    cid = repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                                 orig_start=4, orig_end=7, original="wiH", replacement="will", kind="misread",
                                 confidence="confident", held_for_review=True, note="page over change limit")
    assert (state(db, blk, 4).status, state(db, blk, 4).in_force) == ("held", False)
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision="accept", correction_id=cid)
    assert (state(db, blk, 4).status, state(db, blk, 4).in_force) == ("accepted", True)


def test_later_pass_never_overwrites_a_reader_decision(db):
    ids, blk, run = _setup(db)
    cid = _confident(db, blk, run)
    repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision="reject", correction_id=cid)
    run2 = repo.insert_run(db, document_id=ids["document_id"], pages=[0], estimate={},
                           confirmed_at="2026-12-13T01:00:00Z")
    stored = repo.store_proposals(db, run2, [
        dict(block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0], orig_start=4, orig_end=7,
             original="wiH", replacement="wilt", kind="misread", confidence="confident"),
    ])
    assert stored == {"stored": 0, "discarded_decided": 1, "discarded_overlap": 0}
    assert state(db, blk, 4).status == "rejected"


def test_later_pass_supersedes_an_undecided_proposal(db):
    ids, blk, run = _setup(db)
    _confident(db, blk, run, replacement="wilt")
    run2 = repo.insert_run(db, document_id=ids["document_id"], pages=[0], estimate={},
                           confirmed_at="2026-12-13T01:00:00Z")
    repo.store_proposals(db, run2, [dict(block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                                         orig_start=4, orig_end=7, original="wiH", replacement="will",
                                         kind="misread", confidence="confident")])
    assert state(db, blk, 4).text_used == "will"


def test_overlapping_in_force_proposals_are_discarded(db):
    ids, blk, run = _setup(db)
    _confident(db, blk, run)
    stored = repo.store_proposals(db, run, [
        dict(block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0], orig_start=5, orig_end=9,
             original="iH o", replacement="X", kind="misread", confidence="confident"),
    ])
    assert stored["discarded_overlap"] == 1 and stored["stored"] == 0


def test_confident_correction_needs_a_replacement_and_edit_needs_text(db):
    _, blk, run = _setup(db)
    with pytest.raises(ValueError, match="replacement"):
        repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                               orig_start=4, orig_end=7, original="wiH", replacement=None, kind="misread",
                               confidence="confident")
    with pytest.raises(ValueError, match="replacement"):
        repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision="edit")
    with pytest.raises(ValueError, match="500"):
        repo.insert_decision(db, block_id=blk["block_id"], orig_start=4, orig_end=7, decision="edit",
                             replacement="x" * 501)
    with pytest.raises(ValueError, match="200"):
        repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                               orig_start=4, orig_end=7, original="wiH", replacement="will", kind="misread",
                               confidence="confident", note="n" * 201)


def test_original_must_match_the_block_text(db):
    _, blk, run = _setup(db)
    with pytest.raises(ValueError, match="original"):
        repo.insert_correction(db, run_id=run, block_id=blk["block_id"], sentence_id=blk["sentence_ids"][0],
                               orig_start=4, orig_end=7, original="xyz", replacement="will", kind="misread",
                               confidence="confident")
