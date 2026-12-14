"""Reader edits create new user-authored versions with valid alignment (FR-030, FR-031)."""

import pytest

from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.edits import EditRejected, create_user_version
from tests.unit.test_regenerate_requests import rendered  # noqa: F401 - fixture


async def test_edit_creates_user_version(rendered):  # noqa: F811
    state, uc, cid, _ = rendered
    base_id = chunks_repo.get_chunk(state.db, cid)["shown_version_id"]
    base = renderings_repo.version_detail(state.db, base_id)
    s1 = base["sentences"][0]
    v = create_user_version(state.db, cid, base_id, [{"rendered_sentence_id": s1["id"], "text": "My own wording."}])
    detail = renderings_repo.version_detail(state.db, v["id"])
    assert detail["author"] == "user" and detail["edited"] is True
    assert detail["provenance_call_id"] is None
    assert detail["based_on_version_id"] == base_id
    assert detail["seq"] == base["seq"] + 1
    assert [s["author"] for s in detail["sentences"]] == ["user", "ai", "ai", "ai"]
    assert detail["sentences"][0]["text"] == "My own wording."
    assert [s["covers"] for s in detail["sentences"]] == [s["covers"] for s in base["sentences"]]
    assert detail["text"] == " ".join(s["text"] for s in detail["sentences"])
    assert chunks_repo.get_chunk(state.db, cid)["shown_version_id"] == v["id"]
    # The earlier version is untouched.
    assert renderings_repo.version_detail(state.db, base_id)["sentences"][0]["text"] == s1["text"]


async def test_editing_an_edited_version_keeps_authors(rendered):  # noqa: F811
    state, uc, cid, _ = rendered
    base_id = chunks_repo.get_chunk(state.db, cid)["shown_version_id"]
    base = renderings_repo.version_detail(state.db, base_id)
    v1 = create_user_version(state.db, cid, base_id, [{"rendered_sentence_id": base["sentences"][0]["id"], "text": "A."}])
    d1 = renderings_repo.version_detail(state.db, v1["id"])
    v2 = create_user_version(state.db, cid, v1["id"], [{"rendered_sentence_id": d1["sentences"][2]["id"], "text": "C."}])
    d2 = renderings_repo.version_detail(state.db, v2["id"])
    assert [s["author"] for s in d2["sentences"]] == ["user", "ai", "user", "ai"]


async def test_emptied_sentence_rejected(rendered):  # noqa: F811
    state, uc, cid, _ = rendered
    base_id = chunks_repo.get_chunk(state.db, cid)["shown_version_id"]
    base = renderings_repo.version_detail(state.db, base_id)
    with pytest.raises(EditRejected):
        create_user_version(state.db, cid, base_id, [{"rendered_sentence_id": base["sentences"][0]["id"], "text": "  "}])
    with pytest.raises(EditRejected):
        create_user_version(state.db, cid, base_id, [{"rendered_sentence_id": "nope", "text": "x"}])
    with pytest.raises(EditRejected):
        create_user_version(state.db, cid, "not-a-version", [])


def test_term_occurrences_dropped_when_string_gone(db, profile):
    """Uses the us2 rendering (with terms) via the service layer directly."""
    import asyncio

    from philreader.db.repo import settings as settings_repo
    from philreader.render.client import FakeModelClient
    from philreader.render.jobs import run_unit
    from philreader.render.profiles import load_pricing
    from philreader.server.app import AppState
    from tests.conftest import RECORDINGS
    from tests.fixtures.scenarios import load, scenario_text
    from philreader.ingest.text_import import import_text
    from philreader.render.prompts import UnitContext

    from tests.conftest import resolved_setting

    settings_repo.set(db, "resolved_model", resolved_setting())
    from philreader.config import Config
    from tests.conftest import ROOT

    state = AppState(config=Config(data_dir=ROOT, profiles_dir=ROOT / "profiles"), db=db,
                     client=FakeModelClient(RECORDINGS), token="t", pricing=load_pricing(ROOT / "profiles"))
    sc = load("us2_kant_terms.json")["scenario"]
    unit_id = import_text(db, profile, title=sc["title"], text=scenario_text(sc)).reading_unit_ids[0]
    asyncio.run(run_unit(state, unit_id))
    cid = UnitContext.load(db, unit_id).chunks[0]["id"]
    base_id = chunks_repo.get_chunk(db, cid)["shown_version_id"]
    base = renderings_repo.version_detail(db, base_id)
    assert len(base["terms"]) == 4
    edits = [{"rendered_sentence_id": base["sentences"][0]["id"],
              "text": "But the expression is not yet precise enough to capture the question just raised."},
             {"rendered_sentence_id": base["sentences"][3]["id"],
              "text": "Even so, he could not know even this much à priori, strictly speaking."}]
    v = create_user_version(db, cid, base_id, edits)
    d = renderings_repo.version_detail(db, v["id"])
    assert len(d["terms"]) == 3  # r1's occurrence is gone; r4's moved
    t4 = next(t for t in d["terms"] if t["rendered_sentence_id"] == d["sentences"][3]["id"])
    assert d["sentences"][3]["text"][t4["r_start"]:t4["r_end"]] == "à priori"


def test_annotations_move_with_the_words_or_are_dropped(db):
    from philreader.db.repo import quality_checks as quality_repo
    from philreader.db.repo import renderings as renderings_repo
    from philreader.render.edits import create_user_version
    from tests.unit.helpers import seed_minimal

    ids = seed_minimal(db)
    base = renderings_repo.insert_rendering_version(
        db, chunk_id=ids["chunk_id"], author="ai", request={"kind": "initial"},
        sentences=[{"text": "We say colo here and will go.", "covers": [ids["sentence_id"]]}],
        preread_version_id=None, provenance_call_id=ids["call_id"], annotations=[
            {"kind": "gloss", "source_sentence_id": ids["sentence_id"], "sentence_index": 0, "r_start": 7,
             "r_end": 11, "word": "colo", "gloss": "g"},
            {"kind": "reading", "source_sentence_id": ids["sentence_id"], "sentence_index": 0, "r_start": 21,
             "r_end": 25, "word": "wiH", "gloss": "will"},
            {"kind": "not_foreign", "word": "bei"}])
    new = create_user_version(db, ids["chunk_id"], base["id"], [
        {"rendered_sentence_id": base["sentence_ids"][0], "text": "Here we say colo and shall go."}])
    got = quality_repo.annotations(db, new["id"])
    assert [a["kind"] for a in got] == ["gloss", "not_foreign"]
    assert (got[0]["r_start"], got[0]["r_end"]) == (12, 16)
