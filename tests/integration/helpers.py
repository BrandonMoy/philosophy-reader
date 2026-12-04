"""Shared helpers for API integration tests (TestClient + FakeModelClient)."""

from __future__ import annotations

import json
import time

from tests.fixtures.scenarios import load, scenario_text


def import_scenario(client, name: str) -> dict:
    sc = load(name)["scenario"]
    r = client.post("/api/documents/text", json={"title": sc["title"], "text": scenario_text(sc)})
    assert r.status_code == 201, r.text
    return r.json()


def estimate(client, unit_id: str) -> dict:
    r = client.post(f"/api/units/{unit_id}/render/estimate", json={"scope": "unit"})
    assert r.status_code == 200, r.text
    return r.json()


def wait_rows(client, unit_id: str, done=("ready", "failed"), timeout: float = 20) -> dict:
    deadline = time.time() + timeout
    unit = None
    while time.time() < deadline:
        unit = client.get(f"/api/units/{unit_id}").json()
        if unit["rows"] and all(r["status"] in done for r in unit["rows"]) and not unit.get("active"):
            return unit
        time.sleep(0.05)
    raise AssertionError(f"rows did not settle: {[r['status'] for r in unit['rows']] if unit else None}")


def render_and_wait(client, unit_id: str) -> dict:
    est = estimate(client, unit_id)
    r = client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 202, r.text
    return wait_rows(client, unit_id)


def read_stream(client, unit_id: str, timeout: float = 20) -> list[dict]:
    events = []
    with client.stream("GET", f"/api/units/{unit_id}/stream", timeout=timeout) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/x-ndjson")
        for line in resp.iter_lines():
            if line.strip():
                events.append(json.loads(line))
    return events


def paid_calls(client) -> list[dict]:
    return [c for c in client.get("/api/calls?limit=1000").json() if c["status"] != "cache_hit"]
