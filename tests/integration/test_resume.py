"""Interrupted renders resume without paying again for completed chunks (research R11)."""

import time

from fastapi.testclient import TestClient

from philreader.db.repo import settings as settings_repo
from philreader.render.client import FakeModelClient
from philreader.server.app import create_app
from tests.conftest import RECORDINGS, TEST_PORT, TEST_TOKEN
from tests.integration.helpers import estimate, import_scenario, wait_rows

BASE = f"http://127.0.0.1:{TEST_PORT}"


def make_client(config, fake):
    app = create_app(config, model_client=fake, session_token=TEST_TOKEN, resolve_models=False)
    settings_repo.set(app.state.pr.db, "resolved_model", {
        "family": "opus", "resolved": "claude-opus-5-5",
        "resolved_at": "2026-12-01T00:00:00.000000Z", "previous": None})
    client = TestClient(app, base_url=BASE)
    client.headers.update({"X-PR-Token": TEST_TOKEN, "Origin": BASE})
    return client


def test_kill_and_resume(config):
    fake = FakeModelClient(RECORDINGS)
    fake.hold_chunks = {"c4.1", "c4.2"}  # these never finish in the first run
    with make_client(config, fake) as client:
        unit_id = import_scenario(client, "us1_kant.json")["reading_unit_id"]
        est = estimate(client, unit_id)
        assert client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]}).status_code == 202
        deadline = time.time() + 20
        while time.time() < deadline:
            rows = client.get(f"/api/units/{unit_id}").json()["rows"]
            if sum(r["status"] == "ready" for r in rows) == 3:
                break
            time.sleep(0.05)
        rows = client.get(f"/api/units/{unit_id}").json()["rows"]
        assert [r["status"] for r in rows[:3]] == ["ready"] * 3
        assert {r["status"] for r in rows[3:]} <= {"pending", "streaming"}
    # App closed mid-render. Restart on the same data directory.
    fake2 = FakeModelClient(RECORDINGS)
    with make_client(config, fake2) as client:
        rows = client.get(f"/api/units/{unit_id}").json()["rows"]
        assert [r["status"] for r in rows] == ["ready"] * 3 + ["pending"] * 2
        est = estimate(client, unit_id)
        assert est["chunks_cached"] == 3
        assert est["includes_preread"] is False
        r = client.post(f"/api/units/{unit_id}/render/resume", json={"estimate_id": est["estimate_id"]})
        assert r.status_code == 202
        unit = wait_rows(client, unit_id)
        assert [r["status"] for r in unit["rows"]] == ["ready"] * 5
        requested = [r.meta.get("chunks") for r in fake2.requests]
        assert requested == [["c4.1"], ["c4.2"]] or sorted(map(tuple, requested)) == [("c4.1",), ("c4.2",)]
        assert all(r.meta.get("kind") != "preread" for r in fake2.requests)
