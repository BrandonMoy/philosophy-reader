"""Family -> newest model resolution (research R8a)."""

import pytest

from philreader.db.repo import settings as settings_repo
from philreader.render.client import ModelError
from philreader.render.models import ModelResolver, pick_newest

MODELS = [
    {"id": "claude-opus-5", "created_at": "2026-02-01T00:00:00Z"},
    {"id": "claude-opus-5-5", "created_at": "2026-09-01T00:00:00Z"},
    {"id": "claude-opus-5-5-20261001", "created_at": "2026-10-01T00:00:00Z"},  # dated snapshot
    {"id": "claude-opus-5-5-fast", "created_at": "2026-10-02T00:00:00Z"},  # variant
    {"id": "claude-sonnet-5-5", "created_at": "2026-11-01T00:00:00Z"},
    {"id": "claude-opus-4-8", "created_at": "2025-12-01T00:00:00Z"},
]


def test_pick_newest_skips_snapshots_and_variants():
    assert pick_newest(MODELS, "opus") == "claude-opus-5-5"
    assert pick_newest(MODELS, "sonnet") == "claude-sonnet-5-5"
    assert pick_newest(MODELS, "haiku") is None


class StubLister:
    def __init__(self, models=None, fail=False):
        self.models, self.fail, self.calls = models or [], fail, 0

    async def list_models(self):
        self.calls += 1
        if self.fail:
            raise ModelError("offline", "No connection.")
        return self.models


async def test_resolve_stores_time_and_previous(db, profile):
    r = ModelResolver(db, StubLister(MODELS[:1]), profile.model)
    assert await r.resolve() == "claude-opus-5"
    r2 = ModelResolver(db, StubLister(MODELS), profile.model)
    assert await r2.resolve() == "claude-opus-5-5"
    info = settings_repo.get(db, "resolved_model")
    assert info["resolved"] == "claude-opus-5-5"
    assert info["previous"] == "claude-opus-5"
    assert info["family"] == "opus"
    assert info["resolved_at"].endswith("Z")
    assert r2.current() == "claude-opus-5-5"


async def test_pin_bypasses_resolution(db, profile):
    from dataclasses import replace

    lister = StubLister(MODELS)
    r = ModelResolver(db, lister, replace(profile.model, pin="claude-opus-4-8"))
    assert await r.resolve() == "claude-opus-4-8"
    assert lister.calls == 0
    assert r.info()["pinned"] is True


async def test_lookup_failure_keeps_last_resolved(db, profile):
    await ModelResolver(db, StubLister(MODELS), profile.model).resolve()
    r = ModelResolver(db, StubLister(fail=True), profile.model)
    assert await r.resolve() == "claude-opus-5-5"


async def test_no_network_first_run_returns_none(db, profile):
    r = ModelResolver(db, StubLister(fail=True), profile.model)
    assert await r.resolve() is None
    assert r.current() is None


async def test_resolve_due_every_24h(db, profile):
    lister = StubLister(MODELS)
    r = ModelResolver(db, lister, profile.model)
    await r.resolve()
    assert not r.due()
    info = settings_repo.get(db, "resolved_model")
    info["resolved_at"] = "2000-01-01T00:00:00Z"
    settings_repo.set(db, "resolved_model", info)
    assert r.due()


async def test_invalid_request_retries_once_on_previous_and_marks_incompatible(db, profile):
    await ModelResolver(db, StubLister(MODELS[:1]), profile.model).resolve()
    r = ModelResolver(db, StubLister(MODELS), profile.model)
    await r.resolve()
    seen = []

    async def call(model):
        seen.append(model)
        if model == "claude-opus-5-5":
            raise ModelError("invalid_request", "bad param")
        return "ok"

    assert await r.call_with_fallback(call) == "ok"
    assert seen == ["claude-opus-5-5", "claude-opus-5"]
    assert "claude-opus-5-5" in settings_repo.get(db, "incompatible_models")
    assert r.current() == "claude-opus-5"
    # Next resolution skips the incompatible model.
    assert await r.resolve() == "claude-opus-5"


async def test_other_errors_are_not_retried(db, profile):
    r = ModelResolver(db, StubLister(MODELS), profile.model)
    await r.resolve()

    async def call(model):
        raise ModelError("rate_limited", "busy")

    with pytest.raises(ModelError):
        await r.call_with_fallback(call)
