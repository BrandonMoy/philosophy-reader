"""Background notes: separate from the rendering, on request, labeled (US7, FR-012, FR-013)."""

from tests.integration.helpers import import_scenario, paid_calls, render_and_wait

SCENARIO = "us7_background.json"


def test_background_generated_once_then_served_from_storage(app_client, fake_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    flagged = [r for r in unit["rows"] if r["background"]["available"]]
    assert [r["chunk_label"] for r in flagged] == ["c4.1", "c4.2"]  # both rows of the flagged paragraph
    assert flagged[0]["background"]["topic"] == "Hume on causation"
    assert all(not r["background"]["available"] for r in unit["rows"][:3])
    cid = flagged[0]["chunk_id"]
    r = app_client.post(f"/api/chunks/{cid}/background", json={})
    assert r.status_code == 200
    note = r.json()["note"]
    assert note["label"] == "AI-generated background"
    assert note["topic"] == "Hume on causation"
    assert "Hume" in note["text"]
    n_calls = len(paid_calls(app_client))
    n_requests = len(fake_client.requests)
    again = app_client.post(f"/api/chunks/{cid}/background", json={}).json()["note"]
    assert again["id"] == note["id"]
    assert len(paid_calls(app_client)) == n_calls and len(fake_client.requests) == n_requests
    call = next(c for c in paid_calls(app_client) if c["purpose"] == "background")
    state = app_client.app.state.pr
    row = state.db.one("SELECT * FROM background_notes WHERE id = ?", (note["id"],))
    assert row["provenance_call_id"] == call["id"] and row["chunk_id"] == cid and row["entry_id"] is None
    # The rendering is untouched.
    assert app_client.get(f"/api/units/{unit_id}").json()["rows"][3]["shown_version"] == unit["rows"][3]["shown_version"]


def test_unflagged_row_has_no_background(app_client):
    unit_id = import_scenario(app_client, SCENARIO)["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    r = app_client.post(f"/api/chunks/{unit['rows'][0]['chunk_id']}/background", json={})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "no_background"
