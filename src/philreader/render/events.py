"""Per-unit event fan-out for the ndjson stream (contracts/http-api.md § Stream events).

Work for a unit (a chapter render, a regeneration) calls ``begin``/``end``. Subscribers receive
the events since the current activity began, then live events, then an end marker when the unit
goes idle, so a client can subscribe just after starting an action without missing anything.
"""

from __future__ import annotations

import asyncio
from typing import Any

END = {"type": "_end"}
MAX_HISTORY = 5000


class UnitBus:
    def __init__(self) -> None:
        self.history: list[dict[str, Any]] = []
        self.subscribers: set[asyncio.Queue] = set()
        self.active = 0

    def begin(self) -> None:
        if self.active == 0:
            self.history.clear()
        self.active += 1

    def end(self) -> None:
        self.active = max(0, self.active - 1)
        if self.active == 0:
            for q in list(self.subscribers):
                q.put_nowait(END)

    def emit(self, event: dict[str, Any]) -> None:
        if len(self.history) < MAX_HISTORY or event["type"] != "chunk_partial":
            self.history.append(event)
        for q in list(self.subscribers):
            q.put_nowait(event)

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        for ev in self.history:
            q.put_nowait(ev)
        if self.active == 0:
            q.put_nowait(END)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)


class EventHub:
    def __init__(self) -> None:
        self.buses: dict[str, UnitBus] = {}

    def bus(self, unit_id: str) -> UnitBus:
        if unit_id not in self.buses:
            self.buses[unit_id] = UnitBus()
        return self.buses[unit_id]

    def emitter(self, unit_id: str):
        bus = self.bus(unit_id)
        return bus.emit
