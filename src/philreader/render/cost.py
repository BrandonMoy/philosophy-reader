"""Pricing lookup and per-call cost (research R12)."""

from __future__ import annotations

import re
from typing import Any

_FAMILY_RE = re.compile(r"^claude-([a-z]+)-")


def price_for(pricing: dict[str, Any], model: str) -> dict[str, float]:
    models = pricing.get("models", {})
    best = None
    for key in models:
        if model.startswith(key) and (best is None or len(key) > len(best)):
            best = key
    if best is not None:
        return models[best]
    m = _FAMILY_RE.match(model or "")
    if m and m.group(1) in pricing.get("families", {}):
        return pricing["families"][m.group(1)]
    if model in pricing.get("families", {}):
        return pricing["families"][model]
    return pricing.get("families", {}).get("opus", {"input": 0, "output": 0, "cache_read": 0,
                                                     "cache_write_5m": 0, "cache_write_1h": 0})


def call_cost(pricing: dict[str, Any] | None, model: str, usage: dict[str, int]) -> float:
    if not pricing or not usage:
        return 0.0
    p = price_for(pricing, model)
    total = (
        usage.get("input_tokens", 0) * p["input"]
        + usage.get("output_tokens", 0) * p["output"]
        + usage.get("cache_read_input_tokens", 0) * p["cache_read"]
        + usage.get("cache_creation_input_tokens", 0) * p["cache_write_5m"]
    )
    return round(total / 1_000_000, 6)
