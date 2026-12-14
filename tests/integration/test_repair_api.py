"""Repair endpoints and job (specs/002-source-repair contracts/http-api.md, FR-008..FR-012)."""

import json

import pytest

from philreader.db.repo import corrections as corr
from tests.integration.repair_helpers import (CASES, case_responder, import_cases_text, key_responder, run_repair,
                                              wait_repair)


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("repair api pdfs"))


def block_states(app, doc_id):
    db = app.state.pr.db
    rows = db.all("""SELECT b.id FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id
                     WHERE u.document_id = ? ORDER BY u.seq, b.seq""", (doc_id,))
    return [s for r in rows for s in corr.span_states(db, r["id"])]


def repair_calls(app):
    return app.state.pr.db.all("SELECT * FROM model_calls WHERE purpose = 'repair' ORDER BY started_at")


def test_text_document_is_damaged_and_estimate_is_local(app_client, fake_client):
    doc_id = import_cases_text(app_client)
    est = app_client.post(f"/api/documents/{doc_id}/repair/estimate", json={}).json()
    assert est["groups_total"] == 1 and est["groups_cached"] == 0 and est["pages"] == [0]
    assert 0 < est["est_usd_low"] < est["est_usd_high"] and est["estimate_id"] and est["model"]
    assert fake_client.requests == []              # estimating makes no model call


def test_repair_needs_one_valid_estimate(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder("confident"))
    r = app_client.post(f"/api/documents/{doc_id}/repair", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_required"
    r = app_client.post(f"/api/documents/{doc_id}/repair", json={"estimate_id": "nope"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_required"
    est = app_client.post(f"/api/documents/{doc_id}/repair/estimate", json={}).json()
    app.state.pr.services["estimates"].expire(est["estimate_id"])
    r = app_client.post(f"/api/documents/{doc_id}/repair", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "estimate_expired"
    assert fake_client.requests == [] and repair_calls(app) == []


def test_clean_and_unusable_documents_are_refused(app_client, pdfs):
    for key, code in (("bookmarks", "not_damaged"), ("unusable", "unusable")):
        r = app_client.post("/api/documents/pdf", files={"file": (key + ".pdf", pdfs[key].read_bytes(), "application/pdf")})
        doc_id = r.json()["document"]["id"]
        r = app_client.post(f"/api/documents/{doc_id}/repair/estimate", json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == code, r.text


def test_damaged_pdf_needs_chapters_first(app_client, pdfs):
    r = app_client.post("/api/documents/pdf", files={"file": ("d.pdf", pdfs["damaged"].read_bytes(), "application/pdf")})
    r = app_client.post(f"/api/documents/{r.json()['document']['id']}/repair/estimate", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "chapters_required"


def test_confident_fixes_apply_when_their_group_finishes_and_calls_are_logged(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    calls = []
    fake_client.responders.append(case_responder("confident", calls))
    _, events = run_repair(app_client, doc_id)
    kinds = [e["type"] for e in events]
    assert {"repair_group", "repair_job", "unit_changed"} <= set(kinds)
    assert events[-1]["type"] == "repair_job" and events[-1]["status"] == "done" and events[-1]["total"] == 1
    states = block_states(app, doc_id)
    assert sorted(s.correction["original"] for s in states) == ["hurnan", "itselfunderstandingly", "sorne", "wiH", "wiH"]
    assert all(s.status == "applied" and s.in_force for s in states)
    rows = repair_calls(app)
    assert len(rows) == 1 and rows[0]["purpose"] == "repair" and rows[0]["status"] == "ok"
    assert all(s.correction["provenance_call_id"] == rows[0]["id"] for s in states)
    # text only: no image or document blocks were sent
    assert all(c["type"] == "text" for req in calls for m in req.messages for c in m["content"])
    # the unit is told it changed, and the reading view shows the same chapter
    unit_id = app_client.get(f"/api/documents/{doc_id}").json()["units"][0]["id"]
    assert any(e.get("unit_id") == unit_id for e in events if e["type"] == "unit_changed")


def test_second_run_is_free_for_cached_groups(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    calls = []
    fake_client.responders.append(case_responder("confident", calls))
    run_repair(app_client, doc_id)
    est, _ = run_repair(app_client, doc_id)
    assert est["groups_cached"] == est["groups_total"] == 1 and est["est_usd_high"] == 0
    assert len(calls) == 1
    statuses = [r["status"] for r in repair_calls(app)]
    assert statuses == ["ok", "cache_hit"]


@pytest.mark.parametrize("name,expect", [("uncertain", {"~~s?tution": "uncertain"}),
                                         ("oversized", {"hurnan": "uncertain"})])
def test_uncertain_and_oversized_proposals_are_never_applied(app_client, app, fake_client, name, expect):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder(name))
    run_repair(app_client, doc_id)
    states = block_states(app, doc_id)
    assert {s.correction["original"]: s.status for s in states} == expect
    assert all(not s.in_force and s.correction["replacement"] is None for s in states)


def test_protected_tokens_become_uncertain_and_the_rest_still_applies(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder("protected"))
    run_repair(app_client, doc_id)
    got = {s.correction["original"]: (s.status, s.correction["note"]) for s in block_states(app, doc_id)}
    assert got["colo"] == ("uncertain", "looked foreign or technical")
    assert got["In-sein"] == ("uncertain", "looked foreign or technical")
    assert got["hurnan"][0] == "applied"


def test_page_over_the_change_limit_is_held_not_applied(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder("over_limit"))
    _, events = run_repair(app_client, doc_id)
    states = block_states(app, doc_id)
    assert states and all(s.status == "held" and not s.in_force for s in states)
    assert any(e.get("flagged_pages") == [0] for e in events if e["type"] == "repair_group" and e["status"] == "done")


def test_malformed_output_is_retried_once_then_the_group_fails_plainly(app_client, app, fake_client):
    doc_id = import_cases_text(app_client)
    calls = []
    fake_client.responders.append(case_responder("malformed", calls))
    _, events = run_repair(app_client, doc_id)
    failed = [e for e in events if e["type"] == "repair_group" and e["status"] == "failed"]
    assert len(failed) == 1 and failed[0]["reason"] and "Traceback" not in failed[0]["reason"]
    assert len(calls) == 2                                           # one retry, no more
    assert "problems" in calls[1].messages[0]["content"][-1]["text"] or "could not be accepted" in calls[1].messages[0]["content"][-1]["text"]
    assert events[-1]["status"] == "partial" and block_states(app, doc_id) == []
    assert {r["status"] for r in repair_calls(app)} == {"invalid"}


def test_damaged_pdf_repair_all_pages_and_one_page(app_client, app, fake_client, pdfs):
    r = app_client.post("/api/documents/pdf", files={"file": ("d.pdf", pdfs["damaged"].read_bytes(), "application/pdf")})
    doc_id = r.json()["document"]["id"]
    prop = app_client.get(f"/api/documents/{doc_id}/boundaries/proposal").json()
    app_client.put(f"/api/documents/{doc_id}/boundaries", json={"boundaries": [
        {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1} for b in prop["boundaries"]]})
    fake_client.responders.append(key_responder(pdfs["damaged"].with_suffix(".key.json")))
    quality = app_client.get(f"/api/documents/{doc_id}/quality").json()
    damaged = [p["file_index"] for p in quality["pages"] if p["verdict"] == "damaged"]
    assert damaged
    one = damaged[0]
    est, _ = run_repair(app_client, doc_id, pages=[one])
    assert est["pages"] == [one]
    first = sorted(s.correction["original"] for s in block_states(app, doc_id) if s.in_force)
    assert first, "the page's fixes should be in force"
    est_all, _ = run_repair(app_client, doc_id)
    assert est_all["pages"] == damaged
    after = [s for s in block_states(app, doc_id) if s.in_force]
    assert len(after) >= len(first)
    # every in-force fix matches the answer key
    key = json.loads(pdfs["damaged"].with_suffix(".key.json").read_text(encoding="utf-8"))
    correct = {it["correct"] for p in key for it in p["items"]}
    assert all(s.text_used in correct for s in after)


# --- review: decisions, accept all, release held (US6, FR-015..FR-018) --------------------------------------

def listed(client, doc_id, **params):
    r = client.get(f"/api/documents/{doc_id}/corrections", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def repaired(app_client, fake_client, case="mixed"):
    doc_id = import_cases_text(app_client)
    fake_client.responders.append(case_responder(case))
    run_repair(app_client, doc_id)
    return doc_id


def by_original(items, original):
    return next(i for i in items if i["original"] == original)


def test_list_corrections_with_filters_and_labels(app_client, fake_client):
    doc_id = repaired(app_client, fake_client)
    items = listed(app_client, doc_id)
    assert {i["original"] for i in items} == {"wiH", "hurnan", "~~s?tution"}
    assert by_original(items, "wiH")["replacement"] == "will" and by_original(items, "wiH")["ai_generated"] is True
    assert by_original(items, "~~s?tution")["status"] == "uncertain"
    assert [i["original"] for i in listed(app_client, doc_id, status="uncertain")] == ["~~s?tution"]
    assert listed(app_client, doc_id, page=7) == []


def test_accept_reject_edit_leave(app_client, app, fake_client):
    doc_id = repaired(app_client, fake_client)
    items = listed(app_client, doc_id)
    wih, hurnan, bad = (by_original(items, o) for o in ("wiH", "hurnan", "~~s?tution"))
    r = app_client.post(f"/api/corrections/{wih['id']}/decision", json={"decision": "accept"})
    assert r.status_code == 200 and r.json()["correction"]["status"] == "accepted" and r.json()["stale_chunks"] == []
    r = app_client.post(f"/api/corrections/{hurnan['id']}/decision", json={"decision": "edit", "replacement": "humane"})
    assert r.json()["correction"]["status"] == "edited" and r.json()["correction"]["replacement"] == "humane"
    assert r.json()["correction"]["ai_generated"] is False
    r = app_client.post(f"/api/corrections/{bad['id']}/decision", json={"decision": "leave"})
    assert r.json()["correction"]["status"] == "left"
    db = app.state.pr.db
    rows = db.all("SELECT decision, author FROM correction_decisions ORDER BY decided_at, id")
    assert [(r["decision"], r["author"]) for r in rows] == [("accept", "reader"), ("edit", "reader"), ("leave", "reader")]


def test_accepting_a_model_suggestion_is_labeled_ai_suggestion(app_client, app, fake_client):
    doc_id = repaired(app_client, fake_client)
    bad = by_original(listed(app_client, doc_id), "~~s?tution")
    r = app_client.post(f"/api/corrections/{bad['id']}/decision", json={"decision": "accept"})
    assert r.status_code == 200 and r.json()["correction"]["status"] == "accepted"
    assert r.json()["correction"]["replacement"] == "substitution" and r.json()["correction"]["ai_generated"] is True
    assert app.state.pr.db.one("SELECT author FROM correction_decisions")["author"] == "ai_suggestion"


def test_decision_validation(app_client, fake_client):
    doc_id = repaired(app_client, fake_client)
    items = listed(app_client, doc_id)
    wih = by_original(items, "wiH")
    post = lambda body: app_client.post(f"/api/corrections/{wih['id']}/decision", json=body)  # noqa: E731
    assert post({"decision": "edit"}).status_code == 422
    assert post({"decision": "edit", "replacement": "x" * 501}).status_code == 422
    assert post({"decision": "edit", "replacement": "two\nlines"}).status_code == 422
    assert post({"decision": "leave"}).status_code == 409                      # only uncertain spans can be left as is
    assert post({"decision": "bogus"}).status_code == 422
    assert app_client.post("/api/corrections/nope/decision", json={"decision": "accept"}).status_code == 404


def test_accept_all_takes_applied_only(app_client, fake_client):
    doc_id = repaired(app_client, fake_client)
    r = app_client.post(f"/api/documents/{doc_id}/pages/0/corrections/accept-all")
    assert r.status_code == 200 and r.json() == {"accepted": 2, "stale_chunks": []}
    items = listed(app_client, doc_id)
    assert {i["status"] for i in items if i["original"] != "~~s?tution"} == {"accepted"}
    assert by_original(items, "~~s?tution")["status"] == "uncertain"            # untouched


def test_a_second_repair_run_does_not_overwrite_decisions(app_client, app, fake_client):
    doc_id = repaired(app_client, fake_client)
    wih = by_original(listed(app_client, doc_id), "wiH")
    app_client.post(f"/api/corrections/{wih['id']}/decision", json={"decision": "reject"})
    run_repair(app_client, doc_id)
    again = by_original(listed(app_client, doc_id), "wiH")
    assert again["status"] == "rejected"


def test_release_held_applies_a_held_page_reversibly(app_client, fake_client):
    doc_id = repaired(app_client, fake_client, case="over_limit")
    held = listed(app_client, doc_id, status="held")
    assert held and app_client.get(f"/api/documents/{doc_id}/quality").json()["repair"]["held_pages"] == [0]
    r = app_client.post(f"/api/documents/{doc_id}/pages/0/corrections/release-held")
    assert r.status_code == 200 and r.json()["applied"] == len(held)
    assert {i["status"] for i in listed(app_client, doc_id)} == {"accepted"}
    one = listed(app_client, doc_id)[0]
    r = app_client.post(f"/api/corrections/{one['id']}/decision", json={"decision": "reject"})
    assert r.json()["correction"]["status"] == "rejected"                       # still individually reversible
