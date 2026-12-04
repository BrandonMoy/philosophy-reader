"""Optional SC-007 self-check (research R15.5)."""

from tests.integration.helpers import import_scenario, wait_rows


def rendered_row(client):
    unit_id = import_scenario(client, "us4_kant_row.json")["reading_unit_id"]
    client.post(f"/api/units/{unit_id}/render", json={})
    return wait_rows(client, unit_id)["rows"][0]


def test_self_check_records_and_summarizes(app_client):
    row = rendered_row(app_client)
    cid, vid = row["chunk_id"], row["shown_version"]["id"]
    assert app_client.get("/api/self-check/summary").json() == {"answered": 0, "before_yes_share": None,
                                                                "after_yes_share": None}
    r = app_client.post(f"/api/chunks/{cid}/self-check", json={"rendering_version_id": vid, "before": "no", "after": "yes"})
    assert r.status_code == 201
    app_client.post(f"/api/chunks/{cid}/self-check", json={"rendering_version_id": vid, "before": "yes", "after": "yes"})
    app_client.post(f"/api/chunks/{cid}/self-check", json={"rendering_version_id": vid, "before": "partly"})
    s = app_client.get("/api/self-check/summary").json()
    assert s["answered"] == 3
    assert s["before_yes_share"] == 1 / 3
    assert s["after_yes_share"] == 1.0
    state = app_client.app.state.pr
    rows = state.db.all("SELECT * FROM self_checks ORDER BY created_at")
    assert [r["rendering_version_id"] for r in rows] == [vid] * 3
    assert [r["after"] for r in rows] == ["yes", "yes", None]


def test_self_check_validation(app_client):
    row = rendered_row(app_client)
    cid = row["chunk_id"]
    r = app_client.post(f"/api/chunks/{cid}/self-check", json={"rendering_version_id": row["shown_version"]["id"],
                                                                "before": "maybe"})
    assert r.status_code == 422
    r = app_client.post(f"/api/chunks/{cid}/self-check", json={"rendering_version_id": "other", "before": "yes"})
    assert r.status_code == 422
