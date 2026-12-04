"""quickstart.md sections 2-4 end to end with the FakeModelClient (no network)."""

import time

from fastapi.testclient import TestClient

from philreader.db.repo import settings as settings_repo
from philreader.render.client import FakeModelClient
from philreader.server.app import create_app
from tests.conftest import RECORDINGS, TEST_PORT, TEST_TOKEN
from tests.fixtures.scenarios import load, scenario_text
from tests.integration.helpers import estimate, paid_calls, render_and_wait, wait_rows

BASE = f"http://127.0.0.1:{TEST_PORT}"


def client_for(config, fake):
    app = create_app(config, model_client=fake, session_token=TEST_TOKEN, resolve_models=False)
    settings_repo.set(app.state.pr.db, "resolved_model", {
        "family": "opus", "resolved": "claude-opus-5-5", "resolved_at": "2026-12-01T00:00:00.000000Z", "previous": None})
    c = TestClient(app, base_url=BASE)
    c.headers.update({"X-PR-Token": TEST_TOKEN, "Origin": BASE})
    return c


def wait_seq(client, unit_id, row, seq):
    deadline = time.time() + 10
    while time.time() < deadline:
        r = client.get(f"/api/units/{unit_id}").json()
        if r["rows"][row]["shown_version"]["seq"] == seq and not r["active"]:
            return r["rows"][row]
        time.sleep(0.05)
    raise AssertionError("no new version")


def test_section_2_pasted_text(config, tmp_path):
    with client_for(config, FakeModelClient(RECORDINGS)) as c:
        sc = load("us2_kant_terms.json")["scenario"]
        doc = c.post("/api/documents/text", json={"title": sc["title"], "text": scenario_text(sc)}).json()
        unit_id = doc["reading_unit_id"]
        est = estimate(c, unit_id)                                     # estimate before rendering
        assert est["chunks_total"] == 2 and est["est_usd_high"] > est["est_usd_low"] > 0
        unit = render_and_wait(c, unit_id)
        assert all(r["status"] == "ready" and r["role_note"] for r in unit["rows"])
        # Term used several times: underlined everywhere and traceable.
        entries = c.get(f"/api/documents/{unit['unit']['document_id']}/glossary").json()
        ap = next(e for e in entries if e["term"] == "à priori")
        assert ap["occurrence_count"] == 8
        # Edit the term, regenerate a later row: the edited form is used.
        c.patch(f"/api/glossary/{ap['entry_id']}", json={"rendered_as": "a priori",
                                                         "gloss": "Known independently of all experience (Kant's sense)."})
        c.post(f"/api/chunks/{unit['rows'][1]['chunk_id']}/regenerate", json={})
        row = wait_seq(c, unit_id, 1, 2)
        assert "a priori" in " ".join(s["text"] for s in row["shown_version"]["sentences"])
        # Version arrows: both versions remain.
        assert len(c.get(f"/api/chunks/{row['chunk_id']}/versions").json()) == 2
        # Edit + copy.
        v = row["shown_version"]
        r = c.post(f"/api/chunks/{row['chunk_id']}/versions", json={
            "based_on_version_id": v["id"], "sentence_edits": [{"rendered_sentence_id": v["sentences"][0]["id"],
                                                                "text": "My rendering of the first sentence."}]})
        assert r.status_code == 201
        assert "edited by reader" in c.get(f"/api/chunks/{row['chunk_id']}/copy-text").json()["text"]
        # Focus mode is a persisted setting.
        assert c.patch("/api/settings", json={"focus_mode": True}).json()["focus_mode"] is True


def test_section_3_pdf_and_pages(config, tmp_path):
    from tests.fixtures.make_pdfs import make_all

    pdfs = make_all(tmp_path / "pdfs")
    with client_for(config, FakeModelClient(RECORDINGS)) as c:
        up = lambda p: c.post("/api/documents/pdf", files={"file": (p.name, p.read_bytes(), "application/pdf")})
        doc = up(pdfs["bookmarks"]).json()["document"]
        prop = c.get(f"/api/documents/{doc['id']}/boundaries/proposal").json()
        assert prop["source"] == "bookmarks"
        units = c.put(f"/api/documents/{doc['id']}/boundaries", json={"boundaries": [
            {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1}
            for b in prop["boundaries"]]}).json()["reading_units"]
        assert len(units) == 3
        unit = c.get(f"/api/units/{units[0]['id']}").json()
        assert unit["rows"][0]["page"]["display"] == "1"
        assert c.get(f"/api/documents/{doc['id']}/pages/{unit['rows'][0]['page']['file_index']}/image").status_code == 200
        headings = up(pdfs["headings"]).json()["document"]
        assert c.get(f"/api/documents/{headings['id']}/boundaries/proposal").json()["inferred"] is True
        scan = up(pdfs["scan"])
        assert scan.status_code == 422 and scan.json()["error"]["code"] == "no_text_layer"


def test_section_4_cache_offline_resume(config):
    fake = FakeModelClient(RECORDINGS)
    fake.hold_chunks = {"c4.1", "c4.2"}
    sc = load("us1_kant.json")["scenario"]
    with client_for(config, fake) as c:
        unit_id = c.post("/api/documents/text", json={"title": sc["title"], "text": scenario_text(sc)}).json()["reading_unit_id"]
        est = estimate(c, unit_id)
        c.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
        deadline = time.time() + 10
        while time.time() < deadline and sum(r["status"] == "ready" for r in c.get(f"/api/units/{unit_id}").json()["rows"]) < 3:
            time.sleep(0.05)
    # Restart; completed rows remain, Resume renders only the rest.
    fake2 = FakeModelClient(RECORDINGS)
    with client_for(config, fake2) as c:
        assert [r["status"] for r in c.get(f"/api/units/{unit_id}").json()["rows"]] == ["ready"] * 3 + ["pending"] * 2
        est = estimate(c, unit_id)
        c.post(f"/api/units/{unit_id}/render/resume", json={"estimate_id": est["estimate_id"]})
        wait_rows(c, unit_id)
        assert len(fake2.requests) == 2
        # Rendering again with nothing changed: every chunk is cached, no paid call.
        before = len(paid_calls(c))
        est = estimate(c, unit_id)
        assert est["chunks_cached"] == est["chunks_total"] and est["est_usd_high"] == 0
        c.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
        wait_rows(c, unit_id)
        assert len(paid_calls(c)) == before
        # Offline: still readable; regenerate says it needs a connection.
        fake2.offline = True
        unit = c.get(f"/api/units/{unit_id}").json()
        assert all(r["shown_version"] for r in unit["rows"])
        r = c.post(f"/api/chunks/{unit['rows'][0]['chunk_id']}/regenerate", json={})
        assert r.status_code == 503 and "internet connection" in r.json()["error"]["message"]
