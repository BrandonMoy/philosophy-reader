"""Cross-reference targets (specs/004 research R10)."""

from philreader.context.references import resolve
from philreader.db.connection import new_id, now_iso
from philreader.db.repo import units as units_repo
from tests.unit.helpers import seed_minimal


def add_unit(db, ids, seq, title, *texts):
    unit = units_repo.insert_unit(db, document_id=ids["document_id"], boundary_set_id=ids["bset_id"], seq=seq,
                                  title=title, text_sha256=new_id())
    blocks = [units_repo.insert_block(db, reading_unit_id=unit, seq=i, kind="paragraph", text=t,
                                      text_sha256=new_id(), word_count=len(t.split())) for i, t in enumerate(texts)]
    return unit, blocks


def test_section_title_and_paragraph_references_resolve(db):
    ids = seed_minimal(db)
    here = ids["unit_id"]
    titled, _ = add_unit(db, ids, 1, "§ 15. The Worldhood", "Text.")
    named, _ = add_unit(db, ids, 2, "Being-in in general", "Text.")
    holder, blocks = add_unit(db, ids, 3, "Chapter Three", "Opening.", "§ 22. Spatiality begins here.")
    assert resolve(db, here, "§15") == (titled, None)
    assert resolve(db, here, "§ 22") == (holder, blocks[1])
    assert resolve(db, here, "Being-in in General.") == (named, None)
    assert resolve(db, here, "p1") == (here, ids["block_id"])


def test_anything_else_gives_no_target(db):
    ids = seed_minimal(db)
    add_unit(db, ids, 1, "§ 150. Far away", "Text.")
    for hint in ("§15", "§", "p9", "page 4", "the next chapter", "", None):
        assert resolve(db, ids["unit_id"], hint) is None, hint


def test_a_unit_confirmed_later_resolves_then(db):
    ids = seed_minimal(db)
    assert resolve(db, ids["unit_id"], "§83") is None
    with db.tx() as conn:
        bset = new_id()
        conn.execute("INSERT INTO boundary_sets VALUES (?, ?, 'user', 'confirmed', '[]', 1, ?)",
                     (bset, ids["document_id"], now_iso()))
    unit = units_repo.insert_unit(db, document_id=ids["document_id"], boundary_set_id=bset, seq=0,
                                  title="§83. The last section", text_sha256=new_id())
    assert resolve(db, ids["unit_id"], "§83") == (unit, None)
