"""Content-addressed request cache (research R11, FR-035)."""

import hashlib
import json

import pytest

from philreader.db.repo import calls as calls_repo
from philreader.render.cache import canonical_json, lookup, request_hash, log_cache_hit
from philreader.render.client import ModelRequest


def make_request(**over):
    base = dict(
        purpose="render",
        model_family="opus",
        model_resolved="claude-opus-5-5",
        prompt_id="render",
        prompt_version="1.0.0",
        profile_id="philosophy",
        profile_version="1.0.0",
        params={"effort": "medium", "max_tokens": 16000, "fallbacks": "default"},
        system="You render philosophy.",
        messages=[{"role": "user", "content": [{"type": "text", "text": "Bewußtsein"}]}],
        output_schema={"type": "object"},
        input_hashes={"chunk_text": "abc"},
    )
    base.update(over)
    return ModelRequest(**base)


def test_canonical_json_sorted_compact_nfc():
    a = canonical_json({"b": 1, "a": ["ä", {"z": 1, "y": 2}]})
    assert a == '{"a":["ä",{"y":2,"z":1}],"b":1}'


def test_hash_is_sha256_of_canonical_fields():
    req = make_request()
    expected = hashlib.sha256(canonical_json({
        "model_resolved": req.model_resolved, "prompt_id": req.prompt_id,
        "prompt_version": req.prompt_version, "profile_id": req.profile_id,
        "profile_version": req.profile_version, "params": req.params,
        "system": req.system, "messages": req.messages,
    }).encode("utf-8")).hexdigest()
    assert request_hash(req) == expected


def test_identical_inputs_identical_hash():
    assert request_hash(make_request()) == request_hash(make_request())
    # Decomposed vs composed text hashes the same (NFC).
    a = make_request(system="Bewußtsein ä")
    b = make_request(system="Bewußtsein ä")
    assert request_hash(a) == request_hash(b)


@pytest.mark.parametrize("field,value", [
    ("model_resolved", "claude-opus-6"),
    ("prompt_version", "1.0.1"),
    ("profile_version", "1.1.0"),
    ("prompt_id", "render_repair"),
    ("profile_id", "other"),
    ("system", "Different system."),
    ("messages", [{"role": "user", "content": "x"}]),
    ("params", {"effort": "medium", "max_tokens": 16000, "fallbacks": "default", "variant": 1}),
    ("params", {"effort": "medium", "max_tokens": 16000, "fallbacks": "default", "preset": "simpler"}),
])
def test_any_changed_field_changes_hash(field, value):
    assert request_hash(make_request(**{field: value})) != request_hash(make_request())


def test_purpose_and_input_hashes_do_not_change_hash():
    # Bookkeeping fields are not request inputs.
    assert request_hash(make_request(input_hashes={"x": 1})) == request_hash(make_request())


def test_cache_hit_returns_stored_response_and_logs_zero_cost(db):
    req = make_request()
    h = request_hash(req)
    assert lookup(db, h) is None
    call_id = calls_repo.start_call(db, req, h)
    calls_repo.finish_call(db, call_id, status="ok", response={"chunks": []},
                           stop_reason="end_turn", usage={"input_tokens": 10, "output_tokens": 5},
                           est_cost_usd=0.01, model_served="claude-opus-5-5")
    hit = lookup(db, h)
    assert hit is not None and hit["id"] == call_id
    assert json.loads(hit["response"]) == {"chunks": []}
    hit_id = log_cache_hit(db, req, h, hit)
    row = db.conn.execute("SELECT * FROM model_calls WHERE id = ?", (hit_id,)).fetchone()
    assert row["status"] == "cache_hit"
    assert row["est_cost_usd"] == 0
    assert row["request_hash"] == h
    # A cache_hit row is never itself returned as a cache source.
    assert lookup(db, h)["id"] == call_id


def test_failed_calls_are_not_cache_hits(db):
    req = make_request()
    h = request_hash(req)
    cid = calls_repo.start_call(db, req, h)
    calls_repo.finish_call(db, cid, status="invalid", response={"chunks": []})
    assert lookup(db, h) is None


async def test_repair_purpose_is_logged_cached_and_replayable(db):
    """T014: a 'repair' call goes through execute(): logged with usage, cached, replayed."""
    from philreader.render.cache import execute
    from philreader.render.client import FakeModelClient

    req = make_request(purpose="repair", prompt_id="repair", params={"max_tokens": 4000})
    client = FakeModelClient()
    client.add(request_hash(req), {"corrections": []},
               usage={"input_tokens": 100, "output_tokens": 20})
    first = await execute(db, client, req)
    assert not first.cached and first.data == {"corrections": []}
    row = db.conn.execute("SELECT purpose, status FROM model_calls WHERE id = ?",
                          (first.call_id,)).fetchone()
    assert (row["purpose"], row["status"]) == ("repair", "ok")
    second = await execute(db, client, req)
    assert second.cached and second.call_id == first.call_id
    assert len(client.requests) == 1
    kinds = [r["status"] for r in db.conn.execute(
        "SELECT status FROM model_calls WHERE purpose = 'repair' ORDER BY rowid")]
    assert kinds == ["ok", "cache_hit"]
