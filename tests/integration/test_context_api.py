"""Context levels over HTTP (specs/004 contracts/http-api.md "Context levels")."""

import pytest

from philreader.db.repo import context as context_repo
from philreader.db.repo import units as units_repo
from tests.integration.test_quality_retry import GOOD, SOURCE, chunk, render, respond

ANSWER = "The sentence sets up the comparison the rest of the section works through."


def context_respond(fake_client, text=ANSWER):
    fake_client.responders.insert(0, lambda req: {"text": text} if req.meta.get("kind") == "context_section" else None)


def context_calls(fake_client):
    return [r for r in fake_client.requests if r.meta.get("kind") == "context_section"]


@pytest.fixture
def unit(app_client, fake_client):
    context_respond(fake_client)
    respond(fake_client, {"c1.1": chunk("c1.1", GOOD)})
    unit_id, payload = render(app_client, SOURCE)
    sid = payload["rows"][0]["source"]["sentences"][0]["id"]
    return unit_id, {"level": "section", "first_sentence_id": sid, "last_sentence_id": sid}


def estimate(client, unit_id, body):
    return client.post(f"/api/units/{unit_id}/context/estimate", json=body)


def load(client, unit_id, body, est):
    return client.post(f"/api/units/{unit_id}/context", json={**body, "estimate_id": est["estimate_id"]})


def test_estimate_then_load_then_served_from_storage(app_client, fake_client, unit):
    unit_id, body = unit
    assert app_client.get(f"/api/units/{unit_id}").json()["context"] == []
    est = estimate(app_client, unit_id, body).json()
    assert est["est_usd_high"] > 0 and est["auto"] is False and context_calls(fake_client) == []
    assert app_client.post(f"/api/units/{unit_id}/context", json=body).json()["error"]["code"] == "estimate_required"
    got = load(app_client, unit_id, body, est).json()
    layer = got["layer"]
    assert (layer["text"], layer["level"], layer["earlier_text"]) == (ANSWER, "section", False)
    assert [u["id"] for u in layer["drawn_units"]] == [unit_id]
    assert got["cost_usd"] > 0 and len(context_calls(fake_client)) == 1
    assert estimate(app_client, unit_id, body).json() == {"layer": layer}
    assert app_client.post(f"/api/units/{unit_id}/context", json=body).json()["layer"]["id"] == layer["id"]
    assert app_client.get(f"/api/units/{unit_id}").json()["context"] == [layer]
    assert len(context_calls(fake_client)) == 1


def test_auto_means_at_or_under_the_limit(app_client, unit):
    unit_id, body = unit
    app_client.patch("/api/settings", json={"context.auto_limit_usd": 1})
    assert estimate(app_client, unit_id, body).json()["auto"] is True
    app_client.patch("/api/settings", json={"context.auto_limit_usd": 0.000001})
    assert estimate(app_client, unit_id, body).json()["auto"] is False


def test_regenerate_needs_its_own_estimate_and_adds_a_layer(app_client, fake_client, unit):
    unit_id, body = unit
    first = load(app_client, unit_id, body, estimate(app_client, unit_id, body).json()).json()["layer"]
    again = {**body, "regenerate": True}
    est = estimate(app_client, unit_id, again).json()
    second = load(app_client, unit_id, again, est).json()["layer"]
    assert second["id"] != first["id"] and len(context_calls(fake_client)) == 2
    assert app_client.get(f"/api/units/{unit_id}").json()["context"] == [second]


def test_errors_store_nothing_and_cached_layers_read_offline(app_client, fake_client, unit, monkeypatch):
    unit_id, body = unit
    bad = {**body, "first_sentence_id": "nope"}
    assert estimate(app_client, unit_id, bad).status_code == 422
    est = estimate(app_client, unit_id, body).json()
    app_client.app.state.pr.services["estimates"].ttl = -1
    assert load(app_client, unit_id, body, est).json()["error"]["code"] == "estimate_expired"
    app_client.app.state.pr.services["estimates"].ttl = 600

    fake_client.responders.insert(0, lambda req: {"text": "  "} if req.meta.get("kind") == "context_section" else None)
    r = load(app_client, unit_id, body, estimate(app_client, unit_id, body).json())
    assert (r.status_code, r.json()["error"]["code"]) == (502, "model_failed")
    assert app_client.get(f"/api/units/{unit_id}").json()["context"] == []
    fake_client.responders.pop(0)

    stored = load(app_client, unit_id, body, estimate(app_client, unit_id, body).json()).json()["layer"]
    fake_client.offline = True
    assert estimate(app_client, unit_id, body).json() == {"layer": stored}
    again = {**body, "regenerate": True}
    r = load(app_client, unit_id, again, estimate(app_client, unit_id, again).json())
    assert (r.status_code, r.json()["error"]["code"]) == (503, "offline")


def test_placeholder_instructions_send_nothing(app_client, fake_client, unit, monkeypatch):
    unit_id, body = unit
    profile = app_client.app.state.pr.profile()
    real = type(profile).prompt
    from dataclasses import replace
    monkeypatch.setattr(type(profile), "prompt", lambda self, name: replace(real(self, name), version="0.0.0")
                        if name == "context_section" else real(self, name))
    r = estimate(app_client, unit_id, body)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "instructions_missing")
    assert context_calls(fake_client) == []


# --- the book level (specs/004 US5) ---------------------------------------------------------------

def book_respond(fake_client):
    def answer(req):
        if req.meta.get("kind") == "context_book":
            return {"text": "The book returns to this in its account of tools."}
        if req.meta.get("kind") == "preread_contents":
            return {"text": "A book in two parts about rooms and tools."}
        return None
    fake_client.responders.insert(0, answer)


def second_unit(state, unit_id):
    """Give the document a second unit, as a confirmed table of contents would."""
    unit = units_repo.get_unit(state.db, unit_id)
    other = units_repo.insert_unit(state.db, document_id=unit["document_id"],
                                   boundary_set_id=unit["boundary_set_id"], seq=1, title="Tools",
                                   text_sha256="x")
    return unit["document_id"], other


def of_kind(fake_client, kind):
    return [r for r in fake_client.requests if r.meta.get("kind") == kind]


def test_a_thin_book_makes_no_call_then_the_survey_makes_it_possible(app_client, fake_client, unit):
    unit_id, body = unit
    book_respond(fake_client)
    state = app_client.app.state.pr
    document_id, _ = second_unit(state, unit_id)
    body = {**body, "level": "book"}
    r = estimate(app_client, unit_id, body)
    error = r.json()["error"]
    assert (r.status_code, error["code"]) == (409, "book_material_missing")
    assert (error["units_total"], error["units_read"], error["has_survey"]) == (2, 1, False)
    assert of_kind(fake_client, "context_book") == []

    base = f"/api/documents/{document_id}/contents-survey"
    assert app_client.post(base, json={}).json()["error"]["code"] == "estimate_required"
    est = app_client.post(f"{base}/estimate").json()
    assert est["est_usd_high"] > 0 and of_kind(fake_client, "preread_contents") == []
    assert app_client.post(base, json={"estimate_id": est["estimate_id"]}).json()["book_map_version"] == 2
    row = state.db.one("SELECT purpose, prompt_id FROM model_calls ORDER BY started_at DESC, rowid DESC LIMIT 1")
    assert tuple(row) == ("preread", "preread_contents")

    layer = load(app_client, unit_id, body, estimate(app_client, unit_id, body).json()).json()["layer"]
    assert layer["level"] == "book" and [u["id"] for u in layer["drawn_units"]] == [unit_id]
    sent = of_kind(fake_client, "context_book")[0]
    wide = sent.messages[0]["content"][0]["text"]
    assert "A book in two parts" in wide and "2. Tools" in wide
    stored = state.db.one("SELECT book_map_id FROM context_layers WHERE id = ?", (layer["id"],))
    assert stored["book_map_id"] is not None


def test_a_finished_pre_read_adds_a_book_map(app_client, fake_client, unit):
    unit_id, _ = unit
    state = app_client.app.state.pr
    document_id = units_repo.get_unit(state.db, unit_id)["document_id"]
    latest = context_repo.latest_book_map(state.db, document_id)
    assert (latest["version"], latest["built_from_unit_ids"]) == (1, [unit_id])
