"""Pricing lookup, per-call cost, and local render estimates (research R12, FR-034)."""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

_FAMILY_RE = re.compile(r"^claude-([a-z]+)-")
DEFAULT_RATIO = 3.6            # characters per token until calibrated from logged usage
RATIO_KEY = "token_ratio"
ESTIMATE_TTL_SECONDS = 600     # an estimate_id is valid for 10 minutes
RANGE = 0.30                   # shown as +-30 %
OUTPUT_FACTOR = 2.0            # output ~ 2 x source tokens: the rendering, its notes, and the role line
THINKING_ALLOWANCE = {"low": 600, "medium": 1500, "high": 3000, "xhigh": 5000, "max": 8000}


def price_for(pricing: dict[str, Any], model: str) -> dict[str, float]:
    models = pricing.get("models", {})
    best = None
    for key in models:
        if model.startswith(key) and (best is None or len(key) > len(best)):
            best = key
    if best is not None:
        return models[best]
    families = pricing.get("families", {})
    m = _FAMILY_RE.match(model or "")
    if m and m.group(1) in families:
        return families[m.group(1)]
    if model in families:
        return families[model]
    return families.get("opus", {"input": 0, "output": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0})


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


# --- estimate math -------------------------------------------------------------------------------

@dataclass
class EstimateInputs:
    system_chars: int                    # render system prompt
    prefix_chars: int                    # block A: chapter text with ids + outline
    preread_system_chars: int
    include_preread: bool
    preread_output_tokens: int
    requests: list[tuple[int, int]]      # per request still to send: (volatile chars, target source chars)
    chunks_total: int
    chunks_cached: int
    thinking_allowance: int
    preread_thinking_allowance: int
    retry_feedback_chars: int | None = None   # set to allow for one quality retry per request (specs/003)


def estimate_cost(inp: EstimateInputs, price: dict[str, float], ratio: float) -> dict[str, Any]:
    def tok(chars: float) -> float:
        return chars / ratio

    total = 0.0
    retry = 0.0                     # if every request were retried once
    if inp.include_preread:
        total += (tok(inp.preread_system_chars) + tok(inp.prefix_chars)) * price["input"]
        total += (inp.preread_output_tokens + inp.preread_thinking_allowance) * price["output"]
    n = len(inp.requests)
    if n:
        prefix = tok(inp.system_chars) + tok(inp.prefix_chars)
        total += prefix * price["cache_write_5m"]
        total += (n - 1) * prefix * price["cache_read"]
        for volatile, source in inp.requests:
            total += tok(volatile) * price["input"]
            total += (OUTPUT_FACTOR * tok(source) + inp.thinking_allowance) * price["output"]
        if inp.retry_feedback_chars is not None:
            # The prefix read from cache; the volatile block, the prior output, and the feedback; the output again.
            for volatile, source in inp.requests:
                output = OUTPUT_FACTOR * tok(source)
                retry += prefix * price["cache_read"]
                retry += (tok(volatile) + output + tok(inp.retry_feedback_chars)) * price["input"]
                retry += (output + inp.thinking_allowance) * price["output"]
    base = total / 1_000_000
    retry /= 1_000_000
    mid = base + 0.5 * retry        # half of the renderings are assumed to be retried
    return {
        "chunks_total": inp.chunks_total,
        "chunks_cached": inp.chunks_cached,
        "requests": n,
        "includes_preread": inp.include_preread,
        "est_usd_low": round(base * (1 - RANGE), 6) if base else 0,
        "est_usd_mid": mid,
        "est_usd_high": round((base + retry) * (1 + RANGE), 6) if base else 0,
    }


FEEDBACK_PROBLEM_CHARS = 500     # the listed failures of one retry, on top of the feedback prompt


def feedback_chars(profile) -> int:
    return len(profile.prompt("render_feedback").body) + FEEDBACK_PROBLEM_CHARS


def token_ratio(db) -> float:
    from philreader.db.repo import settings as settings_repo

    data = settings_repo.get(db, RATIO_KEY)
    if not data or not data.get("tokens"):
        return DEFAULT_RATIO
    return data["chars"] / data["tokens"]


def update_ratio(db, *, chars: int, tokens: int) -> None:
    """Refine characters-per-token from actual usage (uncached input only)."""
    if chars <= 0 or tokens <= 0:
        return
    from philreader.db.repo import settings as settings_repo

    data = settings_repo.get(db, RATIO_KEY) or {"chars": 0, "tokens": 0}
    settings_repo.set(db, RATIO_KEY, {"chars": data["chars"] + chars, "tokens": data["tokens"] + tokens})


def request_chars(req) -> int:
    n = len(req.system)
    for m in req.messages:
        for c in m["content"] if isinstance(m["content"], list) else [{"text": m["content"]}]:
            n += len(c.get("text", ""))
    return n


# --- estimate store ------------------------------------------------------------------------------

@dataclass
class EstimateStore:
    clock: Callable[[], float] = time.time
    ttl: float = ESTIMATE_TTL_SECONDS
    _items: dict[str, dict[str, Any]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, unit_id: str, estimate: dict[str, Any]) -> str:
        est_id = uuid.uuid4().hex
        with self._lock:
            self._items[est_id] = {"unit_id": unit_id, "created": self.clock(), "estimate": estimate}
        return est_id

    def check(self, est_id: str | None, unit_id: str) -> str:
        item = self._items.get(est_id or "")
        if item is None or item["unit_id"] != unit_id:
            return "missing"
        if self.clock() - item["created"] > self.ttl:
            return "expired"
        return "ok"

    def get(self, est_id: str) -> dict[str, Any]:
        return self._items[est_id]["estimate"]

    def expires_at(self, est_id: str) -> float:
        return self._items[est_id]["created"] + self.ttl

    def expire(self, est_id: str) -> None:
        with self._lock:
            if est_id in self._items:
                self._items[est_id]["created"] = self.clock() - self.ttl - 1


# --- unit estimate service -----------------------------------------------------------------------

def unit_estimate(state, unit_id: str) -> dict[str, Any]:
    """Estimate the cost of rendering every chunk of a unit that is not yet ready."""
    from philreader.db.repo import renderings as renderings_repo
    from philreader.render.prompts import UnitContext, block_b, chunk_system

    profile = state.profile()
    uc = UnitContext.load(state.db, unit_id)
    model = state.resolver().current() or profile.model.family
    pending = [c["id"] for c in uc.chunks if c["status"] != "ready"]
    cached = len(uc.chunks) - len(pending)
    preread = renderings_repo.latest_preread(state.db, unit_id, status="ready")
    chapter = uc.chapter_text()
    outline_chars = 120 * max(1, len(uc.blocks) // 4)
    requests = []
    for batch in uc.plan_batches(profile, pending):
        volatile = len(block_b(profile, uc, batch, [], None, None, None))
        source = sum(len(uc.chunk_text(c)) for c in batch)
        requests.append((volatile, source))
    ratio = token_ratio(state.db)
    inputs = EstimateInputs(
        system_chars=len(chunk_system(profile)),
        prefix_chars=len(chapter) + outline_chars,
        preread_system_chars=len(profile.system_prompt("preread")),
        include_preread=preread is None and bool(pending),
        preread_output_tokens=int(len(chapter) / ratio * 0.15) + 40 * len(uc.blocks),
        requests=requests,
        chunks_total=len(uc.chunks),
        chunks_cached=cached,
        thinking_allowance=THINKING_ALLOWANCE.get(profile.model.render_effort, 1500),
        preread_thinking_allowance=THINKING_ALLOWANCE.get(profile.model.preread_effort, 600),
        retry_feedback_chars=feedback_chars(profile),
    )
    est = estimate_cost(inputs, price_for(state.pricing, model), ratio)
    est["model"] = model
    return est
