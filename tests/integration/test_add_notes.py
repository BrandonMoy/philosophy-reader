"""Adding notes to rows rendered before they existed (specs/004 contracts/http-api.md "Notes for older rows")."""

from philreader.db.repo import renderings as renderings_repo
from tests.integration.helpers import wait_rows
from tests.integration.test_quality_retry import GOOD, SECOND, SECOND_GOOD, SOURCE, chunk, render, respond

THIRD = "The harbour master records each ship that enters and writes down where it came from."
THIRD_GOOD = "Whoever runs the port notes every arriving boat along with its point of origin."
TEXT = f"{SOURCE}\n\n{SECOND}\n\n{THIRD}"


def old_and_new(fake_client):
    """The first answers carry no role, as renderings made before spec 004 do not; later ones do."""
    old = {"c1.1": chunk("c1.1", GOOD), "c2.1": chunk("c2.1", SECOND_GOOD), "c3.1": chunk("c3.1", THIRD_GOOD)}
    respond(fake_client, old)
    added = []

    def with_role(req):
        if req.meta.get("kind") != "render" or len(added) == 0:
            return None
        return {"chunks": [{**old[x], "role_in_paragraph": "Adds a point.", "notes": []} for x in req.meta["chunks"]]}

    fake_client.responders.insert(0, with_role)
    return added


def test_only_rows_without_a_role_are_offered_and_rendered(app_client, fake_client):
    switch = old_and_new(fake_client)
    unit_id, unit = render(app_client, TEXT)
    assert unit["rows_without_notes"] == 3
    edited = unit["rows"][1]
    r = app_client.post(f"/api/chunks/{edited['chunk_id']}/versions", json={
        "based_on_version_id": edited["shown_version"]["id"],
        "sentence_edits": [{"rendered_sentence_id": edited["shown_version"]["sentences"][0]["id"],
                            "text": "In my own words."}]})
    assert r.status_code == 201, r.text
    assert app_client.get(f"/api/units/{unit_id}").json()["rows_without_notes"] == 2
    assert app_client.post(f"/api/units/{unit_id}/add-notes", json={}).status_code == 409

    switch.append(True)
    est = app_client.post(f"/api/units/{unit_id}/add-notes/estimate").json()
    assert (est["chunks_total"], est["chunks_cached"], est["includes_preread"]) == (2, 0, False)
    assert est["est_usd_high"] > 0
    before = len(fake_client.requests)
    r = app_client.post(f"/api/units/{unit_id}/add-notes", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 202, r.text
    after = wait_rows(app_client, unit_id)
    sent = [x.meta["chunks"] for x in fake_client.requests[before:] if x.meta.get("kind") == "render"]
    assert sorted(sent) == [["c1.1"], ["c3.1"]]
    assert after["rows_without_notes"] == 0
    assert [r["shown_version"]["role_in_paragraph"] for r in after["rows"]] == ["Adds a point.", None,
                                                                            "Adds a point."]
    state = app_client.app.state.pr
    assert len(renderings_repo.versions_for_chunk(state.db, unit["rows"][0]["chunk_id"])) == 2


def test_a_failed_row_keeps_the_rendering_it_had(app_client, fake_client):
    switch = old_and_new(fake_client)
    unit_id, unit = render(app_client, TEXT)  # one batch, so each later request is a new one
    shown = [r["shown_version"]["id"] for r in unit["rows"]]
    switch.append(True)
    fake_client.responders.insert(0, lambda req: {"chunks": []} if req.meta.get("kind") in
                                  ("render", "render_repair") else None)
    est = app_client.post(f"/api/units/{unit_id}/add-notes/estimate").json()
    app_client.post(f"/api/units/{unit_id}/add-notes", json={"estimate_id": est["estimate_id"]})
    after = wait_rows(app_client, unit_id)
    assert [(r["status"], r["shown_version"]["id"]) for r in after["rows"]] == [("ready", v) for v in shown]
    assert after["rows_without_notes"] == 3
