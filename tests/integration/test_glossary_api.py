"""Glossary API and its effect on rendering (US2, FR-016, FR-018, FR-019, SC-004)."""

import time

from tests.integration.helpers import import_scenario, read_stream, render_and_wait, wait_rows

SCENARIO = "us2_kant_terms.json"


def rendered(client):
    unit_id = import_scenario(client, SCENARIO)["reading_unit_id"]
    unit = render_and_wait(client, unit_id)
    return unit_id, unit


def entry_by_term(client, doc_id, term):
    return next(e for e in client.get(f"/api/documents/{doc_id}/glossary").json() if e["term"] == term)


def test_preread_candidates_become_ai_entries(app_client):
    unit_id, unit = rendered(app_client)
    doc_id = unit["unit"]["document_id"]
    entries = app_client.get(f"/api/documents/{doc_id}/glossary").json()
    assert {e["term"] for e in entries} == {"à priori", "à posteriori", "empirical knowledge"}
    ap = entry_by_term(app_client, doc_id, "à priori")
    assert ap["origin"] == "ai" and ap["state"] == "active"
    assert ap["occurrence_count"] == 8  # SC-004: every occurrence is recorded


def test_every_occurrence_uses_glossary_form_and_traces_to_source(app_client):
    unit_id, unit = rendered(app_client)
    ap = entry_by_term(app_client, unit["unit"]["document_id"], "à priori")
    for row in unit["rows"]:
        sv = row["shown_version"]
        sents = {s["id"]: s for s in sv["sentences"]}
        srcs = {s["id"]: s for s in row["source"]["sentences"]}
        for t in sv["terms"]:
            if t["entry_id"] != ap["entry_id"]:
                continue
            assert sents[t["rendered_sentence_id"]]["text"][t["r_start"]:t["r_end"]] == "à priori"
            assert row["source"]["text"][t["s_start"]:t["s_end"]] == "à priori"
            assert t["source_sentence_id"] in sents[t["rendered_sentence_id"]]["covers"]
            assert t["source_sentence_id"] in srcs


def test_entry_detail_versions_and_occurrences(app_client):
    unit_id, unit = rendered(app_client)
    ap = entry_by_term(app_client, unit["unit"]["document_id"], "à priori")
    detail = app_client.get(f"/api/glossary/{ap['entry_id']}").json()
    assert detail["term"] == "à priori" and detail["origin"] == "ai"
    assert len(detail["versions"]) == 1
    assert len(detail["occurrences"]) == 8
    occ = detail["occurrences"][0]
    assert {"chunk_id", "rendered_sentence_id", "r_start", "r_end", "source_sentence_id", "s_start", "s_end",
            "page_display"} <= set(occ)
    assert len(detail["source_matches"]) == 8  # deterministic surface-form scan of the source


def test_create_patch_delete(app_client):
    unit_id, unit = rendered(app_client)
    doc_id = unit["unit"]["document_id"]
    r = app_client.post(f"/api/documents/{doc_id}/glossary", json={"term": "understanding", "gloss": "The faculty of concepts."})
    assert r.status_code == 201
    eid = r.json()["entry_id"]
    assert r.json()["origin"] == "user"
    r = app_client.patch(f"/api/glossary/{eid}", json={"gloss": "Kant's faculty of concepts."})
    assert r.status_code == 200
    detail = app_client.get(f"/api/glossary/{eid}").json()
    assert [v["seq"] for v in detail["versions"]] == [1, 2]
    assert detail["gloss"] == "Kant's faculty of concepts."
    r = app_client.delete(f"/api/glossary/{eid}")
    assert r.status_code == 200
    detail = app_client.get(f"/api/glossary/{eid}").json()
    assert detail["state"] == "removed"
    assert len(detail["versions"]) == 3  # tombstone; nothing deleted
    r = app_client.post(f"/api/documents/{doc_id}/glossary", json={"term": "", "gloss": "x"})
    assert r.status_code == 422


def test_patch_creates_user_version_that_preread_cannot_override(app_client, fake_client):
    unit_id, unit = rendered(app_client)
    doc_id = unit["unit"]["document_id"]
    ap = entry_by_term(app_client, doc_id, "à priori")
    app_client.patch(f"/api/glossary/{ap['entry_id']}", json={"rendered_as": "a priori"})
    # A later automatic merge (e.g. a pre-read of another unit) proposes the AI form again.
    from philreader.glossary import service

    state = app_client.app.state.pr
    assert service.merge_candidates(state.db, doc_id, [{"term": "à priori", "surface_forms": ["à priori"],
                                                       "rendered_as": "à priori", "gloss": "AI"}], None) == []
    cur = entry_by_term(app_client, doc_id, "à priori")
    assert (cur["origin"], cur["rendered_as"]) == ("user", "a priori")


def test_regeneration_after_edit_uses_edited_form(app_client, fake_client):
    unit_id, unit = rendered(app_client)
    doc_id = unit["unit"]["document_id"]
    ap = entry_by_term(app_client, doc_id, "à priori")
    r = app_client.patch(f"/api/glossary/{ap['entry_id']}", json={
        "rendered_as": "a priori", "gloss": "Known independently of all experience (Kant's sense)."})
    assert r.status_code == 200
    row = unit["rows"][1]
    r = app_client.post(f"/api/chunks/{row['chunk_id']}/regenerate", json={})
    assert r.status_code == 202
    deadline = time.time() + 10
    while time.time() < deadline:
        u = app_client.get(f"/api/units/{unit_id}").json()
        if u["rows"][1]["shown_version"]["seq"] == 2:
            break
        time.sleep(0.05)
    u = wait_rows(app_client, unit_id)
    new = u["rows"][1]["shown_version"]
    assert new["seq"] == 2
    assert "a priori" in " ".join(s["text"] for s in new["sentences"])
    # The edited entry version was sent with the request.
    req = [x for x in fake_client.requests if x.meta.get("variant") == 1][-1]
    assert "a priori" in req.messages[0]["content"][1]["text"]
    edited_version = app_client.get(f"/api/glossary/{ap['entry_id']}").json()["versions"][-1]["id"]
    assert edited_version in req.input_hashes["glossary_entry_versions"]
    term_versions = {t["entry_version_id"] for t in new["terms"] if t["entry_id"] == ap["entry_id"]}
    assert term_versions == {edited_version}


def test_glossary_changed_event(app_client):
    doc = import_scenario(app_client, SCENARIO)
    unit_id = doc["reading_unit_id"]
    est = app_client.post(f"/api/units/{unit_id}/render/estimate", json={"scope": "unit"}).json()
    app_client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
    events = read_stream(app_client, unit_id)
    changed = [e for e in events if e["type"] == "glossary_changed"]
    assert changed and len(changed[0]["entry_ids"]) == 3


def test_kind_and_confusable_with_round_trip(app_client):
    doc = app_client.post("/api/documents/text", json={"title": "K", "text": "The world is wide."}).json()
    doc_id = doc["document"]["id"]
    r = app_client.post(f"/api/documents/{doc_id}/glossary",
                        json={"term": "world", "gloss": "g", "kind": "special_sense", "confusable_with": ["earth"]})
    assert r.status_code == 201, r.text
    entry = app_client.get(f"/api/documents/{doc_id}/glossary").json()[0]
    assert entry["kind"] == "special_sense" and entry["confusable_with"] == ["earth"]
    app_client.patch(f"/api/glossary/{entry['entry_id']}", json={"kind": "foreign"})
    detail = app_client.get(f"/api/glossary/{entry['entry_id']}").json()
    assert detail["kind"] == "foreign" and detail["confusable_with"] == ["earth"]
    for bad in ({"kind": "nonsense"}, {"confusable_with": ["x" * 81]}):
        assert app_client.patch(f"/api/glossary/{entry['entry_id']}", json=bad).status_code == 422
