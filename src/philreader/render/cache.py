"""Content-addressed cache over the model-call log (research R11, FR-035).

``execute`` is the one path through which every model call goes: hash, cache lookup, call,
log (with usage and estimated cost), and plain-language failure. Identical requests are never
paid for twice.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from typing import Any

from philreader.db.connection import Database
from philreader.db.repo import calls as calls_repo
from philreader.render.client import ModelClient, ModelError, ModelRequest, TextCallback

HASHED_FIELDS = ("model_resolved", "prompt_id", "prompt_version", "profile_id", "profile_version",
                 "params", "system", "messages")


def _nfc(value: Any) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        return {_nfc(k): _nfc(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_nfc(v) for v in value]
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(_nfc(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def request_hash(req: ModelRequest) -> str:
    payload = {name: getattr(req, name) for name in HASHED_FIELDS}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def lookup(db: Database, h: str):
    return calls_repo.find_ok(db, h)


def log_cache_hit(db: Database, req: ModelRequest, h: str, source) -> str:
    return calls_repo.insert_cache_hit(db, req, h, source)


@dataclass
class CallOutcome:
    call_id: str          # the call whose response is used (provenance)
    log_id: str           # the row written for this attempt (== call_id unless cached)
    data: Any
    cached: bool
    cost_usd: float
    model_served: str | None
    usage: dict[str, int]


async def execute(db: Database, client: ModelClient, req: ModelRequest, *, pricing: dict | None = None,
                  on_text: TextCallback | None = None, use_cache: bool = True,
                  validate=None, on_start=None) -> CallOutcome:
    """Run one model call through the cache and the call log.

    ``validate(data) -> list[str]`` (optional) runs before the call is finalized; a non-empty
    error list finalizes it as ``invalid`` (so it is never replayed from cache) and raises
    ``InvalidOutput`` carrying the errors and the call id.
    """
    from philreader.render.cost import call_cost

    h = request_hash(req)
    if use_cache:
        hit = lookup(db, h)
        if hit is not None:
            data = json.loads(hit["response"])
            if validate is None or not validate(data):
                log_id = log_cache_hit(db, req, h, hit)
                if on_start is not None:
                    on_start(hit["id"])
                if on_text is not None:
                    await _replay(on_text, hit["response"])
                return CallOutcome(call_id=hit["id"], log_id=log_id, data=data, cached=True, cost_usd=0.0,
                                   model_served=hit["model_served"], usage={})
    call_id = calls_repo.start_call(db, req, h)
    if on_start is not None:
        on_start(call_id)
    try:
        result = await client.stream(req, on_text)
    except ModelError as err:
        res = err.result
        usage = res.usage if res else {}
        cost = call_cost(pricing, res.model_served or req.model_resolved, usage) if (res and pricing) else 0.0
        calls_repo.finish_call(
            db, call_id, status="refused" if err.kind == "refusal" else "error",
            response=None, stop_reason=res.stop_reason if res else None, usage=usage, est_cost_usd=cost,
            model_served=res.model_served if res else None, error=f"{err.kind}: {err.detail or err.message}")
        err.call_id = call_id  # type: ignore[attr-defined]
        raise
    cost = call_cost(pricing, result.model_served or req.model_resolved, result.usage) if pricing else 0.0
    _calibrate(db, req, result.usage)
    errors = validate(result.data) if validate is not None else []
    calls_repo.finish_call(db, call_id, status="invalid" if errors else "ok", response=result.data,
                           stop_reason=result.stop_reason, usage=result.usage, est_cost_usd=cost,
                           model_served=result.model_served,
                           error=("; ".join(errors)[:2000] if errors else None))
    if errors:
        raise InvalidOutput(errors, call_id, result.data, cost)
    return CallOutcome(call_id=call_id, log_id=call_id, data=result.data, cached=False, cost_usd=cost,
                       model_served=result.model_served, usage=result.usage)


def _calibrate(db: Database, req: ModelRequest, usage: dict[str, int]) -> None:
    from philreader.render.cost import request_chars, update_ratio

    tokens = (usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
              + usage.get("cache_creation_input_tokens", 0))
    if tokens:
        update_ratio(db, chars=request_chars(req), tokens=tokens)


class InvalidOutput(Exception):
    def __init__(self, errors: list[str], call_id: str, data: Any, cost_usd: float = 0.0):
        self.errors, self.call_id, self.data, self.cost_usd = errors, call_id, data, cost_usd
        super().__init__("; ".join(errors))


async def _replay(on_text: TextCallback, text: str, size: int = 512) -> None:
    from philreader.render.client import _emit

    for i in range(0, len(text), size):
        await _emit(on_text, text[i:i + size])
