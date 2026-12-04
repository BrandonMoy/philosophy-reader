"""Offline reading (FR-036, SC-009): rendered content stays readable; model actions say why they can't run."""

from tests.integration.helpers import import_scenario, render_and_wait


def test_rendered_unit_readable_and_actions_report_offline(app_client, fake_client):
    unit_id = import_scenario(app_client, "us7_background.json")["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    flagged = next(r for r in unit["rows"] if r["background"]["available"])
    stored = app_client.post(f"/api/chunks/{flagged['chunk_id']}/background", json={}).json()["note"]

    fake_client.offline = True
    n_requests = len(fake_client.requests)
    # Everything already stored is served from local storage.
    again = app_client.get(f"/api/units/{unit_id}").json()
    assert [r["shown_version"]["id"] for r in again["rows"]] == [r["shown_version"]["id"] for r in unit["rows"]]
    assert app_client.get(f"/api/documents/{unit['unit']['document_id']}/glossary").status_code == 200
    assert app_client.post(f"/api/chunks/{flagged['chunk_id']}/background", json={}).json()["note"]["id"] == stored["id"]
    cid = unit["rows"][0]["chunk_id"]
    assert app_client.get(f"/api/chunks/{cid}/copy-text").status_code == 200
    # Actions that need the model return 503 offline with the plain message.
    for path in (f"/api/chunks/{cid}/regenerate", f"/api/chunks/{cid}/retry",
                 f"/api/chunks/{unit['rows'][1]['chunk_id']}/sentences/{unit['rows'][1]['shown_version']['sentences'][0]['id']}/regenerate"):
        r = app_client.post(path, json={})
        assert r.status_code == 503, path
        err = r.json()["error"]
        assert err["code"] == "offline" and err["retryable"] is True
        assert "needs an internet connection" in err["message"]
    # The second row of the same paragraph asks the identical question: served from the cache, offline.
    other = app_client.post(f"/api/chunks/{unit['rows'][4]['chunk_id']}/background", json={})
    assert other.status_code == 200 and other.json()["note"]["text"] == stored["text"]
    assert len(fake_client.requests) == n_requests
    assert app_client.get("/api/health").json()["online"] is False


def test_render_offline_503(app_client, fake_client):
    unit_id = import_scenario(app_client, "us1_kant.json")["reading_unit_id"]
    est = app_client.post(f"/api/units/{unit_id}/render/estimate", json={"scope": "unit"}).json()
    fake_client.offline = True
    r = app_client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 503 and r.json()["error"]["code"] == "offline"
    assert all(row["status"] == "none" for row in app_client.get(f"/api/units/{unit_id}").json()["rows"])


def test_background_never_generated_is_offline(app_client, fake_client):
    unit_id = import_scenario(app_client, "us7_background.json")["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    fake_client.offline = True
    r = app_client.post(f"/api/chunks/{unit['rows'][3]['chunk_id']}/background", json={})
    assert r.status_code == 503 and r.json()["error"]["code"] == "offline"
