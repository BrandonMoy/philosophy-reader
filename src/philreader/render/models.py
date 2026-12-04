"""Family -> newest model resolution (research R8a)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any, Awaitable, Callable, TypeVar

from philreader.db.connection import Database, now_iso, parse_iso
from philreader.db.repo import settings as settings_repo
from philreader.render.client import ModelError
from philreader.render.profiles import ModelSettings

T = TypeVar("T")
RESOLVE_EVERY = timedelta(hours=24)
KEY = "resolved_model"
INCOMPATIBLE_KEY = "incompatible_models"


def pick_newest(models: list[dict[str, Any]], family: str, exclude: set[str] | frozenset = frozenset()) -> str | None:
    # Version segments are 1-2 digits; dated snapshots (-20261001) and variants (-fast) are skipped.
    pattern = re.compile(rf"^claude-{re.escape(family)}-\d{{1,2}}(-\d{{1,2}})*$")
    candidates = [m for m in models if pattern.match(m["id"]) and m["id"] not in exclude]
    if not candidates:
        return None
    return max(candidates, key=lambda m: (str(m["created_at"]), m["id"]))["id"]


class ModelResolver:
    def __init__(self, db: Database, client, settings: ModelSettings, key: str = KEY):
        self.db = db
        self.client = client
        self.settings = settings
        self.key = key

    def _stored(self) -> dict[str, Any] | None:
        return settings_repo.get(self.db, self.key)

    def info(self) -> dict[str, Any]:
        if self.settings.pin:
            return {"family": self.settings.family, "resolved": self.settings.pin, "resolved_at": None,
                    "previous": None, "pinned": True}
        stored = self._stored() or {}
        return {"family": self.settings.family, "resolved": stored.get("resolved"),
                "resolved_at": stored.get("resolved_at"), "previous": stored.get("previous"),
                "pinned": False, "changed_at": stored.get("changed_at")}

    def current(self) -> str | None:
        if self.settings.pin:
            return self.settings.pin
        stored = self._stored()
        if not stored or stored.get("family") != self.settings.family:
            return None
        return stored.get("resolved")

    def due(self) -> bool:
        if self.settings.pin:
            return False
        stored = self._stored()
        if not stored or not stored.get("resolved_at"):
            return True
        return datetime.now(UTC) - parse_iso(stored["resolved_at"]) >= RESOLVE_EVERY

    async def resolve(self) -> str | None:
        if self.settings.pin:
            return self.settings.pin
        stored = self._stored() or {}
        try:
            models = await self.client.list_models()
        except ModelError:
            return self.current()
        incompatible = set(settings_repo.get(self.db, INCOMPATIBLE_KEY, []))
        newest = pick_newest(models, self.settings.family, exclude=incompatible)
        if newest is None:
            return self.current()
        same_family = stored.get("family") == self.settings.family
        previous = stored.get("resolved") if same_family else None
        value = {"family": self.settings.family, "resolved": newest, "resolved_at": now_iso(),
                 "previous": stored.get("previous") if previous == newest else previous,
                 "changed_at": stored.get("changed_at") if previous == newest else (now_iso() if previous else None)}
        settings_repo.set(self.db, self.key, value)
        return newest

    def mark_incompatible(self, model: str) -> str | None:
        incompatible = list(settings_repo.get(self.db, INCOMPATIBLE_KEY, []))
        if model not in incompatible:
            incompatible.append(model)
            settings_repo.set(self.db, INCOMPATIBLE_KEY, incompatible)
        stored = self._stored() or {}
        previous = stored.get("previous")
        if previous:
            settings_repo.set(self.db, self.key, {**stored, "resolved": previous, "previous": None,
                                             "changed_at": now_iso()})
        return previous

    async def call_with_fallback(self, fn: Callable[[str], Awaitable[T]]) -> T:
        model = self.current()
        if model is None:
            raise ModelError("offline", "No model has been resolved yet; connect to the internet and try again.")
        try:
            return await fn(model)
        except ModelError as err:
            if err.kind != "invalid_request" or self.settings.pin:
                raise
            previous = self.mark_incompatible(model)
            if not previous:
                raise
            return await fn(previous)
