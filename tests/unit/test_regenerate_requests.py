"""Regeneration requests: presets, hints, variants, and single-sentence regeneration (FR-029/030, R11)."""

import pytest

from philreader.db.repo import calls as calls_repo
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.cache import request_hash
from philreader.render.client import FakeModelClient
from philreader.render.prompts import UnitContext, build_chunk_request, build_sentence_request
from tests.conftest import RECORDINGS

MODEL = "claude-opus-5-5"


@pytest.fixture
async def rendered(config, tmp_path):
    """A rendered one-row unit (us4 scenario) on a fresh database with the fake client."""
    from philreader.db.connection import Database
    from philreader.db.repo import settings as settings_repo
    from philreader.render.jobs import run_unit
    from philreader.render.profiles import load_pricing
    from philreader.server.app import AppState
    from tests.fixtures.scenarios import import_scenario, load

    db = Database.open(config.db_path)
    settings_repo.set(db, "resolved_model", {"family": "opus", "resolved": MODEL,
                                             "resolved_at": "2026-12-01T00:00:00.000000Z", "previous": None})
    client = FakeModelClient(RECORDINGS)
    state = AppState(config=config, db=db, client=client, token="t", pricing=load_pricing(config.profiles_dir))

    class Env:
        pass

    env = Env()
    env.state = state
    sc = load("us4_kant_row.json")["scenario"]
    unit_id = await import_scenario(env, sc)
    await run_unit(state, unit_id)
    uc = UnitContext.load(db, unit_id)
    yield state, uc, uc.chunks[0]["id"], client
    db.close()


async def test_preset_and_hint_enter_request_and_hash(rendered):
    state, uc, cid, _ = rendered
    profile = state.profile()
    pre = renderings_repo.latest_preread(state.db, uc.unit["id"], status="ready")
    base = build_chunk_request(profile, MODEL, uc, [cid], pre, []).request
    p = build_chunk_request(profile, MODEL, uc, [cid], pre, [], preset="simpler").request
    h = build_chunk_request(profile, MODEL, uc, [cid], pre, [], hint="Use shorter sentences.").request
    assert p.params["preset"] == "simpler" and h.params["hint"] == "Use shorter sentences."
    assert "<style_hint>" in h.messages[0]["content"][1]["text"]
    assert len({request_hash(x) for x in (base, p, h)}) == 3
    with pytest.raises(ValueError):
        build_chunk_request(profile, MODEL, uc, [cid], pre, [], hint="x" * 501)


async def test_bare_regenerate_uses_next_unused_variant_and_repeat_is_cache_hit(rendered):
    from philreader.render.chunk_render import next_variant, regenerate

    state, uc, cid, client = rendered
    assert next_variant(state, cid) == 1
    await regenerate(state, cid, emit=lambda e: None)
    v = renderings_repo.version_detail(state.db, chunks_repo.get_chunk(state.db, cid)["shown_version_id"])
    assert v["request"]["variant"] == 1 and v["seq"] == 2
    assert next_variant(state, cid) == 2
    # Repeating the same variant is served from the cache: no new request reaches the client.
    n = len(client.requests)
    await regenerate(state, cid, emit=lambda e: None, variant=1)
    assert len(client.requests) == n
    rows = calls_repo.list_calls(state.db, 50)
    assert rows[0]["status"] == "cache_hit"


async def test_sentence_regenerate_changes_one_sentence_only(rendered):
    from philreader.render.chunk_render import regenerate, regenerate_sentence

    state, uc, cid, client = rendered
    await regenerate(state, cid, emit=lambda e: None)                      # variant 1 version
    before_id = chunks_repo.get_chunk(state.db, cid)["shown_version_id"]
    before = renderings_repo.version_detail(state.db, before_id)
    target = before["sentences"][1]
    res = await regenerate_sentence(state, cid, target["id"], emit=lambda e: None)
    assert res.ready == [cid]
    after = renderings_repo.version_detail(state.db, chunks_repo.get_chunk(state.db, cid)["shown_version_id"])
    assert after["based_on_version_id"] == before_id
    assert after["request"]["kind"] == "sentence" and after["request"]["sentence_id"] == target["id"]
    assert len(after["sentences"]) == len(before["sentences"])
    for i, (a, b) in enumerate(zip(before["sentences"], after["sentences"])):
        assert a["covers"] == b["covers"]
        if i == 1:
            assert a["text"] != b["text"]
        else:
            assert a["text"] == b["text"]
    req = client.requests[-1]
    assert req.purpose == "render_sentence" and req.prompt_id == "render_sentence"
    assert req.meta["sentence"] == "r2"
    call = calls_repo.get_call(state.db, after["provenance_call_id"])
    assert call["purpose"] == "render_sentence"


async def test_sentence_request_builder(rendered):
    state, uc, cid, _ = rendered
    pre = renderings_repo.latest_preread(state.db, uc.unit["id"], status="ready")
    vid = chunks_repo.get_chunk(state.db, cid)["shown_version_id"]
    v = renderings_repo.version_detail(state.db, vid)
    sr = build_sentence_request(state.profile(), MODEL, uc, cid, pre, [], v, v["sentences"][2]["id"])
    req = sr.request
    assert req.system == state.profile().system_prompt("render_sentence")
    text = req.messages[0]["content"][1]["text"]
    assert "[r3]" in text and "s1.3" in text
    assert req.messages[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert sr.target_rid == "r3"


async def test_refusal_marks_failed_but_keeps_shown_version(rendered):
    from philreader.render.chunk_render import regenerate

    state, uc, cid, _ = rendered
    shown = chunks_repo.get_chunk(state.db, cid)["shown_version_id"]
    res = await regenerate(state, cid, emit=lambda e: None, preset="more_literal")
    chunk = chunks_repo.get_chunk(state.db, cid)
    assert chunk["status"] == "failed"
    assert "declined" in chunk["failure_reason"]
    assert chunk["shown_version_id"] == shown
    assert res.failed
