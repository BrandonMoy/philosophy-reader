"""The checks stay quick enough to run on every rendering and on opening a long chapter (specs/003 plan)."""

import time

from philreader.checks.run import Checker, catch_up
from philreader.db.repo import calls as calls_repo
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.client import ModelRequest
from philreader.render.prompts import UnitContext
from tests.integration.test_quality_retry import NEAR, SOURCE

ROWS = 150


def stored_unit(client):
    text = "\n\n".join(f"{n}. {SOURCE}" for n in range(1, ROWS + 1))
    unit_id = client.post("/api/documents/text", json={"title": "Long", "text": text}).json()["reading_unit_id"]
    state = client.app.state.pr
    earlier = ModelRequest(purpose="render", model_family="opus", model_resolved="m", prompt_id="render",
                           prompt_version="1", profile_id="philosophy", profile_version="1", params={}, system="",
                           messages=[])
    call_id = calls_repo.start_call(state.db, earlier, "perf")
    calls_repo.finish_call(state.db, call_id, status="ok", response={})
    for c in chunks_repo.chunks_for_unit(state.db, unit_id):
        sentence = state.db.one("SELECT id FROM source_sentences WHERE block_id = ?", (c["block_id"],))
        v = renderings_repo.insert_rendering_version(
            state.db, chunk_id=c["id"], author="ai", request={"kind": "initial"},
            sentences=[{"text": NEAR, "covers": [sentence["id"]]}], preread_version_id=None,
            provenance_call_id=call_id)
        chunks_repo.mark_ready(state.db, c["id"], v["id"])
    return state, unit_id


def test_one_check_and_a_long_catch_up(app_client):
    state, unit_id = stored_unit(app_client)
    uc = UnitContext.load(state.db, unit_id)
    assert len(uc.chunks) >= ROWS
    checker = Checker(state, uc)
    first = uc.chunks[0]
    checker.check_version(first["id"], first["shown_version_id"])     # the word list loads once
    best = min(timed(lambda: checker.check_version(first["id"], first["shown_version_id"])) for _ in range(5))
    assert best < 0.020, f"one check took {best * 1000:.1f} ms"
    took = timed(lambda: catch_up(state, uc))
    assert took < 1.0, f"catching up {ROWS} rows took {took:.2f} s"
    assert quality_repo.get_quality(state.db, uc.chunks[-1]["shown_version_id"])["flags"]


def timed(work) -> float:
    start = time.perf_counter()
    work()
    return time.perf_counter() - start
