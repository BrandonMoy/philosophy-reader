"""The book map and the availability rule (specs/004 research R9)."""

from philreader.context import book_map
from philreader.db.connection import new_id, now_iso
from philreader.db.repo import context as context_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import units as units_repo
from tests.unit.helpers import seed_minimal


def book(db, *titles):
    """A new document whose confirmed table of contents holds these units. The call id is for survey rows."""
    row = db.one("SELECT id FROM model_calls LIMIT 1")
    call = row["id"] if row else seed_minimal(db)["call_id"]
    doc, bset = new_id(), new_id()
    with db.tx() as conn:
        conn.execute("""INSERT INTO documents (id, title, kind, original_sha256, original_path, page_numbering,
                            imported_at, profile_id) VALUES (?, 'B', 'text', ?, NULL, 'none', ?, 'philosophy')""",
                     (doc, doc, now_iso()))
        conn.execute("INSERT INTO boundary_sets VALUES (?, ?, 'user', 'confirmed', '[]', 0, ?)",
                     (bset, doc, now_iso()))
    units = [units_repo.insert_unit(db, document_id=doc, boundary_set_id=bset, seq=i, title=t,
                                    text_sha256=new_id()) for i, t in enumerate(titles)]
    return doc, units, call


def preread(db, unit_id, summary):
    renderings_repo.insert_preread(db, reading_unit_id=unit_id, status="ready", glossary_candidates=[],
                                   provenance_call_id=db.one("SELECT id FROM model_calls LIMIT 1")["id"],
                                   outline=[{"heading": "H", "summary": summary, "blocks": ["p1"]}])


def test_assembled_from_the_latest_outlines_in_book_order_and_only_on_change(db):
    doc, (a, b, c), _ = book(db, "One", "Two", "Three")
    assert book_map.refresh(db, doc) is None
    preread(db, c, "third")
    preread(db, a, "old first")
    preread(db, a, "newer first")  # a later pre-read of the same unit replaces its outline
    first = book_map.refresh(db, doc)  # also how books pre-read before spec 004 get their map
    assert (first["version"], first["built_from_unit_ids"]) == (1, [a, c])
    assert first["text"].index("newer first") < first["text"].index("third") and "old first" not in first["text"]
    assert book_map.refresh(db, doc)["version"] == 1
    preread(db, b, "second")
    assert book_map.refresh(db, doc)["built_from_unit_ids"] == [a, b, c]
    assert context_repo.latest_book_map(db, doc)["version"] == 2


def test_the_survey_is_carried_forward(db):
    doc, (a, _), call = book(db, "One", "Two")
    assert book_map.refresh(db, doc, contents_survey="A book about rooms.", survey_call_id=call)["version"] == 1
    preread(db, a, "first")
    later = book_map.refresh(db, doc)
    assert (later["version"], later["contents_survey"], later["survey_call_id"]) == (2, "A book about rooms.", call)


def test_enough_material(db):
    doc, units, _ = book(db, "One", "Two", "Three", "Four")
    for read, unit in enumerate(units[:3], start=1):
        preread(db, unit, "s")
        found = book_map.material(db, doc)
        assert (found["units_total"], found["units_read"], found["available"]) == (4, read, read >= 3)
    other, (a, _), call = book(db, "A", "B")
    preread(db, a, "s")
    assert book_map.material(db, other)["available"] is False
    book_map.refresh(db, other, contents_survey="Survey.", survey_call_id=call)
    assert book_map.material(db, other)["available"] is True
    single, (only,), _ = book(db, "Alone")
    preread(db, only, "s")
    assert book_map.material(db, single)["available"] is False
