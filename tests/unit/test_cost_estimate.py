"""Local cost estimate (research R12, FR-034)."""

import pytest

from philreader.render.cost import EstimateInputs, EstimateStore, estimate_cost, token_ratio, update_ratio

PRICE = {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write_5m": 5.0, "cache_write_1h": 8.0}


def inputs(**over):
    base = dict(
        system_chars=3600, prefix_chars=36000, preread_system_chars=3600,
        include_preread=True, preread_output_tokens=2000,
        requests=[  # (volatile_chars, source_chars) per request still to send
            (3600, 1800), (3600, 1800), (3600, 1800),
        ],
        chunks_total=4, chunks_cached=1, thinking_allowance=1000, preread_thinking_allowance=500,
    )
    base.update(over)
    return EstimateInputs(**base)


def test_estimate_formula():
    est = estimate_cost(inputs(), PRICE, ratio=3.6)
    # tokens: system 1000, prefix 10000, volatile 1000, source 500 per request
    prefix = 1000 + 10000
    expected_preread = ((1000 + 10000) * 4.0 + (2000 + 500) * 20.0) / 1e6
    write = prefix * 5.0 / 1e6           # one cache write
    reads = 2 * prefix * 0.2 / 1e6       # remaining requests read the prefix
    volatile = 3 * 1000 * 4.0 / 1e6
    output = 3 * (1.3 * 500 + 1000) * 20.0 / 1e6
    mid = expected_preread + write + reads + volatile + output
    assert est["est_usd_mid"] == pytest.approx(mid, rel=1e-6)
    assert est["est_usd_low"] == pytest.approx(mid * 0.7, rel=1e-6)
    assert est["est_usd_high"] == pytest.approx(mid * 1.3, rel=1e-6)
    assert est["chunks_total"] == 4 and est["chunks_cached"] == 1
    assert est["includes_preread"] is True


def test_cached_chunks_cost_nothing():
    est = estimate_cost(inputs(requests=[], include_preread=False, chunks_cached=4), PRICE, ratio=3.6)
    assert est["est_usd_low"] == est["est_usd_high"] == 0


def test_ratio_changes_estimate():
    a = estimate_cost(inputs(), PRICE, ratio=3.6)["est_usd_mid"]
    b = estimate_cost(inputs(), PRICE, ratio=3.0)["est_usd_mid"]
    assert b > a


def test_ratio_refinement(db):
    assert token_ratio(db) == 3.6
    update_ratio(db, chars=7200, tokens=2400)
    assert token_ratio(db) == pytest.approx(3.0, rel=0.05)
    update_ratio(db, chars=0, tokens=0)  # ignored
    assert token_ratio(db) == pytest.approx(3.0, rel=0.05)


def test_estimate_store_expiry():
    now = [1000.0]
    store = EstimateStore(clock=lambda: now[0])
    est_id = store.add("unit1", {"x": 1})
    assert store.check(est_id, "unit1") == "ok"
    assert store.check(est_id, "unit2") == "missing"
    assert store.check("nope", "unit1") == "missing"
    now[0] += 9 * 60
    assert store.check(est_id, "unit1") == "ok"
    now[0] += 61
    assert store.check(est_id, "unit1") == "expired"
    assert store.get(est_id)["x"] == 1
    assert store.expires_at(est_id) == 1000.0 + 600
