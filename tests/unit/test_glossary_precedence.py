"""Glossary precedence rules 1-4 (data-model.md, FR-019, Principle V)."""

from philreader.db.repo import glossary as glossary_repo
from philreader.glossary import service as glossary
from philreader.ingest.text_import import import_text

CAND = {"term": "Dasein", "surface_forms": ["Dasein", "Dasein's"], "rendered_as": "Dasein",
        "gloss": "The kind of being that we ourselves are."}


def doc(db, profile):
    return import_text(db, profile, title="T", text="Dasein is an entity. Dasein's being is at issue.").document_id


def test_key_is_nfc_casefolded():
    assert glossary.normalize_key("  Bewußtsein ") == glossary.normalize_key("BEWUSSTSEIN")
    assert glossary.normalize_key("ä priori") == glossary.normalize_key("Ä PRIORI")
    assert glossary.normalize_key("being  in   the world") == "being in the world"


def test_merge_creates_ai_entry(db, profile):
    d = doc(db, profile)
    changed = glossary.merge_candidates(db, d, [CAND], None)
    assert len(changed) == 1
    v = glossary_repo.current_version(db, changed[0])
    assert (v["origin"], v["state"], v["seq"], v["term"]) == ("ai", "active", 1, "Dasein")
    assert v["surface_forms"] == ["Dasein", "Dasein's"]


def test_duplicates_map_to_one_entry(db, profile):
    d = doc(db, profile)
    dup = {**CAND, "term": "dasein", "surface_forms": ["dasein"]}
    changed = glossary.merge_candidates(db, d, [CAND, dup], None)
    assert len(changed) == 1
    entries = glossary_repo.entries_with_current(db, d)
    assert len(entries) == 1
    assert set(entries[0]["surface_forms"]) == {"Dasein", "Dasein's", "dasein"}


def test_merge_over_ai_version_adds_version_only_if_changed(db, profile):
    d = doc(db, profile)
    eid = glossary.merge_candidates(db, d, [CAND], None)[0]
    assert glossary.merge_candidates(db, d, [CAND], None) == []  # identical -> no new version
    changed = glossary.merge_candidates(db, d, [{**CAND, "gloss": "Being-there."}], None)
    assert changed == [eid]
    v = glossary_repo.current_version(db, eid)
    assert (v["seq"], v["origin"], v["gloss"]) == (2, "ai", "Being-there.")


def test_user_version_blocks_ai_merge(db, profile):
    d = doc(db, profile)
    eid = glossary.merge_candidates(db, d, [CAND], None)[0]
    glossary.edit_entry(db, eid, gloss="My gloss", rendered_as="Dasein (being-there)")
    before = glossary_repo.versions(db, eid)
    assert glossary.merge_candidates(db, d, [{**CAND, "gloss": "AI wants this"}], None) == []
    after = glossary_repo.versions(db, eid)
    assert len(after) == len(before)
    cur = glossary_repo.current_version(db, eid)
    assert (cur["origin"], cur["gloss"], cur["rendered_as"]) == ("user", "My gloss", "Dasein (being-there)")


def test_user_tombstone_blocks_re_adding(db, profile):
    d = doc(db, profile)
    eid = glossary.merge_candidates(db, d, [CAND], None)[0]
    glossary.remove_entry(db, eid)
    cur = glossary_repo.current_version(db, eid)
    assert (cur["state"], cur["origin"]) == ("removed", "user")
    assert glossary.merge_candidates(db, d, [CAND], None) == []
    assert glossary_repo.current_version(db, eid)["state"] == "removed"
    # Nothing was deleted: all versions are kept.
    assert [v["seq"] for v in glossary_repo.versions(db, eid)] == [1, 2]


def test_only_active_versions_supplied(db, profile):
    d = doc(db, profile)
    a, = glossary.merge_candidates(db, d, [CAND], None)
    b, = glossary.merge_candidates(db, d, [{"term": "being", "surface_forms": ["being"], "rendered_as": "being",
                                             "gloss": "g"}], None)
    glossary.remove_entry(db, b)
    active = glossary.active_entries(db, d)
    assert [e["entry_id"] for e in active] == [a]
    rel = glossary.relevant_entries(db, d, ["Dasein's being is at issue."])
    assert [e["entry_id"] for e in rel] == [a]


def test_user_create_and_edit_are_user_versions(db, profile):
    d = doc(db, profile)
    eid = glossary.create_entry(db, d, term="entity", gloss="A thing that is.")
    v = glossary_repo.current_version(db, eid)
    assert (v["origin"], v["rendered_as"], v["surface_forms"]) == ("user", "entity", ["entity"])
    # Creating an existing key adds a user version to the same entry.
    eid2 = glossary.create_entry(db, d, term="Entity", gloss="Changed.")
    assert eid2 == eid
    assert glossary_repo.current_version(db, eid)["seq"] == 2
    assert [e["term"] for e in glossary.user_entries(db, d)] == ["Entity"]


def test_user_entries_excludes_ai_and_removed(db, profile):
    d = doc(db, profile)
    glossary.merge_candidates(db, d, [CAND], None)
    eid = glossary.create_entry(db, d, term="entity", gloss="g")
    glossary.remove_entry(db, eid)
    assert glossary.user_entries(db, d) == []


def test_kind_and_confusable_with_are_the_readers_once_edited(db):
    from philreader.db.repo import documents as docs_repo
    from philreader.glossary import service

    doc = docs_repo.insert_document(db, title="K", kind="text", original_sha256="k", original_path=None,
                                    page_numbering="none", profile_id="philosophy")
    cand = {"term": "world", "surface_forms": ["world"], "rendered_as": "world", "gloss": "g", "kind": "special_sense"}
    eid, = service.merge_candidates(db, doc, [cand], None)
    assert service.active_entries(db, doc)[0]["kind"] == "special_sense"
    service.edit_entry(db, eid, kind="term", confusable_with=[" earth ", ""])
    assert service.merge_candidates(db, doc, [cand], None) == []
    entry = service.active_entries(db, doc)[0]
    assert entry["kind"] == "term" and entry["confusable_with"] == ["earth"]
    service.edit_entry(db, eid, gloss="new")
    assert service.active_entries(db, doc)[0]["confusable_with"] == ["earth"]
