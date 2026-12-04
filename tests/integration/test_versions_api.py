"""Per-row actions over HTTP (US4, FR-029-032)."""

import time

from tests.integration.helpers import import_scenario, wait_rows

SCENARIO = "us4_kant_row.json"


def rendered_row(client):
    doc = import_scenario(client, SCENARIO)
    unit_id = doc["reading_unit_id"]
    assert client.post(f"/api/units/{unit_id}/render", json={}).status_code == 202  # one chunk: no estimate
    unit = wait_rows(client, unit_id)
    return unit_id, unit["rows"][0]


def wait_seq(client, unit_id, seq, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        u = client.get(f"/api/units/{unit_id}").json()
        row = u["rows"][0]
        if (row["shown_version"] or {}).get("seq") == seq and not u["active"]:
            return row
        if row["status"] == "failed" and not u["active"]:
            return row
        time.sleep(0.05)
    raise AssertionError("version did not appear")


def test_regenerate_variants_and_versions(app_client):
    unit_id, row = rendered_row(app_client)
    cid = row["chunk_id"]
    r = app_client.post(f"/api/chunks/{cid}/regenerate", json={"preset": "simpler"})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "pending" and body["est_usd"] >= 0
    assert wait_seq(app_client, unit_id, 2)["shown_version"]["request"]["preset"] == "simpler"
    app_client.post(f"/api/chunks/{cid}/regenerate", json={"hint": "Use shorter sentences."})
    assert wait_seq(app_client, unit_id, 3)["shown_version"]["request"]["hint"] == "Use shorter sentences."
    app_client.post(f"/api/chunks/{cid}/regenerate", json={})
    v4 = wait_seq(app_client, unit_id, 4)["shown_version"]
    assert v4["request"]["variant"] == 1 and v4["count"] == 4
    versions = app_client.get(f"/api/chunks/{cid}/versions").json()
    assert [v["seq"] for v in versions] == [1, 2, 3, 4]
    assert [v["author"] for v in versions] == ["ai"] * 4
    one = app_client.get(f"/api/chunks/{cid}/versions/{versions[1]['id']}").json()
    assert one["seq"] == 2 and one["sentences"]


def test_shown_version_pointer(app_client):
    unit_id, row = rendered_row(app_client)
    cid = row["chunk_id"]
    app_client.post(f"/api/chunks/{cid}/regenerate", json={"preset": "simpler"})
    wait_seq(app_client, unit_id, 2)
    first = app_client.get(f"/api/chunks/{cid}/versions").json()[0]["id"]
    r = app_client.put(f"/api/chunks/{cid}/shown-version", json={"version_id": first})
    assert r.status_code == 200
    assert app_client.get(f"/api/units/{unit_id}").json()["rows"][0]["shown_version"]["id"] == first
    r = app_client.put(f"/api/chunks/{cid}/shown-version", json={"version_id": "nope"})
    assert r.status_code == 422
    assert len(app_client.get(f"/api/chunks/{cid}/versions").json()) == 2  # nothing deleted


def test_sentence_regenerate_endpoint(app_client):
    unit_id, row = rendered_row(app_client)
    cid = row["chunk_id"]
    app_client.post(f"/api/chunks/{cid}/regenerate", json={"preset": "simpler"})
    app_client.post(f"/api/chunks/{cid}/regenerate", json={"hint": "Use shorter sentences."})
    # Wait until both are done (they run one at a time per row: the second waits or is refused).
    deadline = time.time() + 10
    while time.time() < deadline and app_client.get(f"/api/units/{unit_id}").json()["active"]:
        time.sleep(0.05)
    versions = app_client.get(f"/api/chunks/{cid}/versions").json()
    app_client.post(f"/api/chunks/{cid}/regenerate", json={})
    row = wait_seq(app_client, unit_id, len(versions) + 1)
    rid = row["shown_version"]["sentences"][1]["id"]
    r = app_client.post(f"/api/chunks/{cid}/sentences/{rid}/regenerate", json={})
    assert r.status_code == 202
    row2 = wait_seq(app_client, unit_id, len(versions) + 2)
    assert row2["shown_version"]["request"]["kind"] == "sentence"
    assert row2["shown_version"]["sentences"][0]["text"] == row["shown_version"]["sentences"][0]["text"]
    assert app_client.post(f"/api/chunks/{cid}/sentences/bogus/regenerate", json={}).status_code == 404


def test_user_edit_and_copy_text(app_client):
    unit_id, row = rendered_row(app_client)
    cid, v = row["chunk_id"], row["shown_version"]
    r = app_client.get(f"/api/chunks/{cid}/copy-text")
    assert r.json()["text"].endswith("\n\n[AI-generated plain-English rendering — Philosophy Reader]")
    assert r.json()["text"].startswith(v["sentences"][0]["text"])
    body = {"based_on_version_id": v["id"],
            "sentence_edits": [{"rendered_sentence_id": v["sentences"][0]["id"], "text": "My wording."}]}
    r = app_client.post(f"/api/chunks/{cid}/versions", json=body)
    assert r.status_code == 201
    new = r.json()["version"]
    assert new["author"] == "user" and new["edited"] is True and new["seq"] == 2
    row = app_client.get(f"/api/units/{unit_id}").json()["rows"][0]
    assert row["shown_version"]["id"] == new["id"]
    text = app_client.get(f"/api/chunks/{cid}/copy-text").json()["text"]
    assert text.startswith("My wording.")
    assert text.endswith("[AI-generated plain-English rendering — Philosophy Reader — edited by reader]")
    old = app_client.get(f"/api/chunks/{cid}/copy-text?version_id={v['id']}").json()["text"]
    assert "edited by reader" not in old
    bad = {**body, "sentence_edits": [{"rendered_sentence_id": v["sentences"][0]["id"], "text": " "}]}
    assert app_client.post(f"/api/chunks/{cid}/versions", json=bad).status_code == 422


def test_previous_version_visible_while_regenerating(app_client, fake_client):
    import asyncio

    unit_id, row = rendered_row(app_client)
    cid = row["chunk_id"]
    fake_client.hold_chunks = {"c1.1"}
    assert app_client.post(f"/api/chunks/{cid}/regenerate", json={"preset": "simpler"}).status_code == 202
    deadline = time.time() + 5
    seen = None
    while time.time() < deadline:
        seen = app_client.get(f"/api/units/{unit_id}").json()["rows"][0]
        if seen["status"] == "streaming":
            break
        time.sleep(0.02)
    assert seen["status"] in ("pending", "streaming")
    assert seen["shown_version"]["seq"] == 1
    assert app_client.post(f"/api/chunks/{cid}/regenerate", json={}).status_code == 409  # busy
    fake_client.hold_chunks = set()


def test_refusal_and_retry(app_client):
    unit_id, row = rendered_row(app_client)
    cid = row["chunk_id"]
    app_client.post(f"/api/chunks/{cid}/regenerate", json={"preset": "more_literal"})
    failed = wait_seq(app_client, unit_id, 99, timeout=10)
    assert failed["status"] == "failed"
    assert "declined" in failed["failure_reason"]
    assert failed["shown_version"]["seq"] == 1
    r = app_client.post(f"/api/chunks/{cid}/retry", json={})
    assert r.status_code == 202


def test_unknown_preset_and_long_hint_rejected(app_client):
    unit_id, row = rendered_row(app_client)
    cid = row["chunk_id"]
    assert app_client.post(f"/api/chunks/{cid}/regenerate", json={"preset": "nope"}).status_code == 422
    assert app_client.post(f"/api/chunks/{cid}/regenerate", json={"hint": "x" * 501}).status_code == 422
