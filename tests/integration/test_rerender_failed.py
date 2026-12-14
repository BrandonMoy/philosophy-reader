"""Catching up stored renderings and rendering the failing ones again (specs/003 research R6, T056)."""

from philreader.db.repo import calls as calls_repo
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.client import ModelRequest
from tests.integration.helpers import paid_calls, wait_rows
from tests.integration.test_quality_retry import GOOD, NEAR, SECOND, SECOND_GOOD, SOURCE, chunk

TEXT = SOURCE + "\n\n" + SECOND


def stored(client, texts=(NEAR, SECOND_GOOD)):
    """A unit whose renderings were stored before checks existed: versions with no results."""
    doc = client.post("/api/documents/text", json={"title": "T", "text": TEXT}).json()
    unit_id = doc["reading_unit_id"]
    state = client.app.state.pr
    ids = []
    earlier = ModelRequest(purpose="render", model_family="opus", model_resolved="m", prompt_id="render",
                           prompt_version="1", profile_id="philosophy", profile_version="1", params={}, system="",
                           messages=[])
    call_id = calls_repo.start_call(state.db, earlier, "stored-before-checks")
    calls_repo.finish_call(state.db, call_id, status="ok", response={})
    for c, text in zip(chunks_repo.chunks_for_unit(state.db, unit_id), texts):
        sentence = state.db.one("SELECT id FROM source_sentences WHERE block_id = ?", (c["block_id"],))
        v = renderings_repo.insert_rendering_version(
            state.db, chunk_id=c["id"], author="ai", request={"kind": "initial"},
            sentences=[{"text": text, "covers": [sentence["id"]]}], preread_version_id=None, provenance_call_id=call_id)
        chunks_repo.mark_ready(state.db, c["id"], v["id"])
        ids.append(c["id"])
    return unit_id, ids


def retry_responder(fake_client, text=GOOD):
    def responder(req):
        if req.meta.get("kind") == "render_feedback":
            return {"chunks": [chunk(label, text) for label in req.meta["chunks"]]}
        return None
    fake_client.responders.append(responder)


def confirm(client, unit_id):
    est = client.post(f"/api/units/{unit_id}/rerender-failed/estimate").json()
    r = client.post(f"/api/units/{unit_id}/rerender-failed", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 202, r.text
    return est, wait_rows(client, unit_id)


def test_opening_checks_stored_renderings_without_a_model_call(app_client, fake_client):
    unit_id, _ = stored(app_client)
    unit = app_client.get(f"/api/units/{unit_id}").json()
    assert [r["shown_version"]["quality"]["flags"] for r in unit["rows"]] == [["too_close"], []]
    assert unit["failed_count"] == 1
    assert fake_client.requests == [] and len(paid_calls(app_client)) == 1     # the one seeded above


def test_only_failing_rows_render_after_confirmation_and_versions_are_kept(app_client, fake_client):
    retry_responder(fake_client)
    unit_id, ids = stored(app_client)
    app_client.get(f"/api/units/{unit_id}")
    r = app_client.post(f"/api/units/{unit_id}/rerender-failed", json={"estimate_id": "bogus"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_required"
    est, unit = confirm(app_client, unit_id)
    assert (est["rows"], est["rows_cached"]) == (1, 0) and 0 < est["est_usd_low"] < est["est_usd_high"]
    assert [r.meta["chunks"] for r in fake_client.requests] == [["c1.1"]]
    assert "Too close" in fake_client.requests[0].messages[2]["content"][0]["text"]
    state = app_client.app.state.pr
    first, retry = renderings_repo.versions_for_chunk(state.db, ids[0])
    assert retry["based_on_version_id"] == first["id"]
    row = unit["rows"][0]
    assert row["shown_version"]["id"] == retry["id"] and row["shown_version"]["quality"]["flags"] == []
    assert unit["failed_count"] == 0


def test_a_row_that_still_fails_is_not_offered_twice(app_client, fake_client):
    retry_responder(fake_client, NEAR)
    unit_id, _ = stored(app_client)
    app_client.get(f"/api/units/{unit_id}")
    _, unit = confirm(app_client, unit_id)
    assert unit["rows"][0]["shown_version"]["quality"]["flags"] == ["too_close"]
    assert unit["failed_count"] == 0


def test_a_retry_that_does_not_align_is_not_offered_again(app_client, fake_client):
    fake_client.responders.append(lambda req: {"chunks": [{"chunk": "c1.1", "sentences": [], "terms": []}]})
    unit_id, ids = stored(app_client)
    app_client.get(f"/api/units/{unit_id}")
    _, unit = confirm(app_client, unit_id)
    assert unit["rows"][0]["status"] == "ready" and unit["failed_count"] == 0
    assert len(renderings_repo.versions_for_chunk(app_client.app.state.pr.db, ids[0])) == 1


def test_reader_edits_and_stale_rows_are_left_out(app_client, fake_client):
    unit_id, ids = stored(app_client, (NEAR, NEAR))
    state = app_client.app.state.pr
    shown = renderings_repo.version_detail(state.db, chunks_repo.get_chunk(state.db, ids[0])["shown_version_id"])
    edited = app_client.post(f"/api/chunks/{ids[0]}/versions", json={
        "based_on_version_id": shown["id"],
        "sentence_edits": [{"rendered_sentence_id": shown["sentences"][0]["id"], "text": NEAR + " Indeed."}]})
    assert edited.status_code == 201
    # The second row's rendering was made from text that has since changed.
    c = chunks_repo.get_chunk(state.db, ids[1])
    v = renderings_repo.insert_rendering_version(
        state.db, chunk_id=ids[1], author="ai", request={"kind": "initial"},
        sentences=[{"text": NEAR, "covers": [state.db.one(
            "SELECT id FROM source_sentences WHERE block_id = ?", (c["block_id"],))["id"]]}],
        preread_version_id=None, source_text_sha256="older text",
        provenance_call_id=state.db.one("SELECT id FROM model_calls")["id"])
    chunks_repo.mark_ready(state.db, ids[1], v["id"])
    unit = app_client.get(f"/api/units/{unit_id}").json()
    assert unit["rows"][1]["stale"] and unit["rows"][1]["shown_version"]["quality"] == {"flags": [], "checked": False}
    assert unit["failed_count"] == 0
    assert app_client.post(f"/api/units/{unit_id}/rerender-failed/estimate").json()["rows"] == 0
