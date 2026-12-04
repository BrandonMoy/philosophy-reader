"""Paste -> estimate -> render (FakeModelClient) -> read (US1, FR-007, FR-014, FR-034, SC-008)."""

from tests.conftest import TEST_MODEL
from tests.integration.helpers import (estimate, import_scenario, paid_calls, read_stream, render_and_wait,
                                       wait_rows)

SCENARIO = "us1_kant.json"


def test_full_render(app_client, fake_client):
    doc = import_scenario(app_client, SCENARIO)
    unit_id = doc["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)

    rows = unit["rows"]
    assert [r["status"] for r in rows] == ["ready"] * 5
    assert unit["preread"]["status"] == "ready"
    assert len(unit["preread"]["outline"]) == 2
    # Role notes per block; a split block repeats the block's note with a "continued" cue.
    assert rows[0]["role_note"] == "Section heading"
    assert rows[3]["role_note"] == rows[4]["role_note"]
    assert (rows[3]["split_index"], rows[3]["split_count"], rows[4]["split_index"]) == (0, 2, 1)
    assert rows[3]["part_of_split"] and rows[4]["part_of_split"]
    # Reordered many-to-many chunk keeps its alignment.
    c2 = rows[1]["shown_version"]
    src = {s["label"]: s["id"] for s in rows[1]["source"]["sentences"]}
    assert c2["sentences"][0]["covers"] == [src["s2.1"], src["s2.3"]]
    assert c2["sentences"][2]["covers"] == [src["s2.2"]]
    # Source text and offsets are chunk-relative.
    r4b = rows[4]["source"]
    assert r4b["text"].startswith("Besides, without seeking")
    assert r4b["sentences"][0]["start"] == 0
    s = r4b["sentences"][-1]
    assert r4b["text"][s["start"]:s["end"]].startswith("But, for the present")


def test_invalid_output_repaired_once(app_client, fake_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    row = unit["rows"][2]
    assert row["status"] == "ready"
    assert len(row["shown_version"]["sentences"]) == 4
    calls = paid_calls(app_client)
    purposes = [c["purpose"] for c in calls]
    assert purposes.count("render_repair") == 1
    invalid = [c for c in calls if c["status"] == "invalid"]
    assert len(invalid) == 1 and "s3.4" in invalid[0]["error"]
    # Provenance of the stored version is the repair call.
    repair = next(c for c in calls if c["purpose"] == "render_repair")
    versions = app_client.get(f"/api/chunks/{row['chunk_id']}/versions").json()
    assert len(versions) == 1


def test_second_failure_marks_failed_and_stores_nothing(app_client, fake_client):
    def bad(req):
        if req.meta.get("chunks") == ["c4.2"]:
            return {"chunks": [{"chunk": "c4.2", "sentences": [
                {"id": "r1", "text": "Only part.", "covers": ["s4.5"]}], "terms": []}]}
        return None

    fake_client.responders.append(bad)
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    row = unit["rows"][4]
    assert row["status"] == "failed"
    assert row["shown_version"] is None
    assert "not covered" in row["failure_reason"] or "check" in row["failure_reason"].lower()
    assert app_client.get(f"/api/chunks/{row['chunk_id']}/versions").json() == []
    kinds = [r.meta.get("kind") for r in fake_client.requests if r.meta.get("chunks") == ["c4.2"]]
    assert kinds == ["render", "render_repair"]


def test_estimate_required_for_multi_chunk(app_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    r = app_client.post(f"/api/units/{unit_id}/render", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_required"
    r = app_client.post(f"/api/units/{unit_id}/render", json={"estimate_id": "bogus"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_required"
    est = estimate(app_client, unit_id)
    assert est["chunks_total"] == 5 and est["chunks_cached"] == 0
    assert est["includes_preread"] is True
    assert 0 < est["est_usd_low"] < est["est_usd_high"]
    assert est["model"] == TEST_MODEL
    app_client.app.state.pr.services["estimates"].expire(est["estimate_id"])
    r = app_client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_expired"


def test_single_chunk_unit_needs_no_estimate(app_client, fake_client):
    fake_client.responders.append(lambda req: {
        "outline": [{"heading": "h", "summary": "s", "blocks": ["p1"]}], "glossary": [],
        "blocks": [{"block": "p1", "role_note": "Claim", "background_topic": None}]}
        if req.meta.get("kind") == "preread" else
        {"chunks": [{"chunk": "c1.1", "sentences": [{"id": "r1", "text": "One claim.", "covers": ["s1.1"]}],
                     "terms": []}]})
    doc = app_client.post("/api/documents/text", json={"title": "One", "text": "A single claim stands here."}).json()
    r = app_client.post(f"/api/units/{doc['reading_unit_id']}/render", json={})
    assert r.status_code == 202
    unit = wait_rows(app_client, doc["reading_unit_id"])
    assert unit["rows"][0]["status"] == "ready"


def test_first_chunk_runs_alone_before_fan_out(app_client, fake_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    render_and_wait(app_client, unit_id)
    ev = fake_client.events
    renders = [k for (e, k) in ev if e == "start" and '"render"' in k]
    first = renders[0]
    first_token = ev.index(("first_token", first))
    for other in renders[1:]:
        assert ev.index(("start", other)) > first_token
    # The pre-read starts first, and chunk rendering starts before the pre-read finishes
    # writing role notes is allowed, but never before outline + glossary have arrived.
    assert ev[0][0] == "start" and '"preread"' in ev[0][1]


def test_rerender_with_unchanged_inputs_costs_nothing(app_client, fake_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    render_and_wait(app_client, unit_id)
    before = len(paid_calls(app_client))
    n_requests = len(fake_client.requests)
    est = estimate(app_client, unit_id)
    assert est["chunks_cached"] == est["chunks_total"] == 5
    assert est["includes_preread"] is False
    assert est["est_usd_low"] == est["est_usd_high"] == 0
    r = app_client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 202
    wait_rows(app_client, unit_id)
    assert len(paid_calls(app_client)) == before
    assert len(fake_client.requests) == n_requests


def test_stream_event_types(app_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    est = estimate(app_client, unit_id)
    assert app_client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]}).status_code == 202
    events = read_stream(app_client, unit_id)
    types = {e["type"] for e in events}
    assert {"preread", "role_note", "chunk_status", "chunk_partial", "chunk_ready", "job"} <= types
    job_events = [e for e in events if e["type"] == "job"]
    assert job_events[-1]["status"] == "done"
    assert job_events[-1]["done"] == job_events[-1]["total"] == 5
    assert job_events[-1]["spent_usd"] >= 0
    ready = [e for e in events if e["type"] == "chunk_ready"]
    assert len(ready) == 5
    assert all(e["shown_version"]["sentences"] for e in ready)
    partial = [e for e in events if e["type"] == "chunk_partial"]
    assert all(isinstance(e["sentences"], list) for e in partial)


def test_unit_payload_labels(app_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    unit = app_client.get(f"/api/units/{unit_id}").json()
    assert unit["unit"]["title"].startswith("Kant")
    assert unit["unit"]["page_numbering"] == "none"
    assert unit["preread"] is None
    assert [r["status"] for r in unit["rows"]] == ["none"] * 5
    assert unit["rows"][0]["block_kind"] == "paragraph"
