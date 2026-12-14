"""In-process render queue (research R2, R9, R11; Complexity Tracking).

One asyncio task per reading unit. The pre-read runs first; chunk rendering starts as soon as
its outline and glossary are in. The first request runs alone until its first token arrives
(so the cached chapter prefix is written once), then the rest fan out with concurrency 4.
Chunk state is persisted on every change, so a restart resets ``pending``/``streaming`` chunks
to ``pending`` and Resume renders only what is not ``ready``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.chunk_render import render_batch
from philreader.render.client import ModelError
from philreader.render.events import EventHub
from philreader.render.prompts import UnitContext

log = logging.getLogger("philreader.jobs")
CONCURRENCY = 4


async def run_unit(state, unit_id: str, *, emit: Callable[[dict[str, Any]], None] | None = None,
                   job_id: str | None = None, concurrency: int = CONCURRENCY) -> dict[str, Any]:
    """Render every chunk of the unit that is not ``ready``. Returns progress counts."""
    from philreader.render.preread import run_preread

    emit = emit or (lambda ev: None)
    db = state.db
    profile = state.profile()
    uc = UnitContext.load(db, unit_id)
    total = len(uc.chunks)
    pending = [c["id"] for c in uc.chunks if c["status"] != "ready"]
    stats = {"spent": 0.0, "done": total - len(pending)}

    def progress(status: str = "running") -> None:
        emit({"type": "job", "job_id": job_id, "status": status, "done": stats["done"], "total": total,
              "spent_usd": round(stats["spent"], 6)})

    for cid in pending:
        chunks_repo.set_status(db, cid, "pending")
        emit({"type": "chunk_status", "chunk_id": cid, "status": "pending", "reason": None})
    progress()

    preread = renderings_repo.latest_preread(db, unit_id, status="ready")
    preread_task: asyncio.Task | None = None
    if pending and preread is None:
        handed: asyncio.Future = asyncio.get_running_loop().create_future()

        def on_handoff(pre: dict[str, Any]) -> None:
            if not handed.done():
                handed.set_result(pre)

        preread_task = asyncio.create_task(run_preread(state, unit_id, emit=emit, on_handoff=on_handoff,
                                                       stats=stats))
        await asyncio.wait({preread_task, handed}, return_when=asyncio.FIRST_COMPLETED)
        if handed.done():
            preread = handed.result()
        else:
            exc = preread_task.exception()
            reason = (exc.message if isinstance(exc, ModelError)
                      else "The chapter pre-read failed, so rendering could not start.")
            for cid in pending:
                chunks_repo.set_status(db, cid, "failed", reason)
                emit({"type": "chunk_status", "chunk_id": cid, "status": "failed", "reason": reason})
            stats["done"] = total
            progress("done")
            return stats

    batches = uc.plan_batches(profile, pending)
    sem = asyncio.Semaphore(concurrency)

    async def run(batch: list[str], on_first_token=None) -> None:
        async with sem:
            res = await render_batch(state, uc, batch, preread, emit=emit, on_first_token=on_first_token)
        stats["spent"] += res.cost_usd
        stats["done"] += len(res.ready) + len(res.failed)
        progress()

    if batches:
        first_token = asyncio.Event()
        first = asyncio.create_task(run(batches[0], on_first_token=first_token.set))
        waiter = asyncio.create_task(first_token.wait())
        await asyncio.wait({first, waiter}, return_when=asyncio.FIRST_COMPLETED)
        waiter.cancel()
        rest = [asyncio.create_task(run(b)) for b in batches[1:]]
        await asyncio.gather(first, *rest)
    if preread_task is not None:
        try:
            await preread_task
        except Exception:  # noqa: BLE001 - role notes are optional once rendering has started
            log.warning("pre-read finished with an error after hand-off", exc_info=True)
    progress("done")
    return stats


class JobManager:
    def __init__(self, state):
        self.state = state
        self.hub = EventHub()
        self.unit_tasks: dict[str, asyncio.Task] = {}
        self.unit_jobs: dict[str, str] = {}
        self.chunk_tasks: dict[str, asyncio.Task] = {}

    def is_active(self, unit_id: str) -> bool:
        return self.hub.bus(unit_id).active > 0

    def busy_chunks(self) -> set[str]:
        return {cid for cid, t in self.chunk_tasks.items() if not t.done()}

    def start_unit(self, unit_id: str, estimate: dict[str, Any], confirmed: bool,
                   work: Callable[..., Awaitable[Any]] | None = None) -> str:
        """Start the unit's one job. ``work(emit, job_id)`` replaces the normal render when given."""
        task = self.unit_tasks.get(unit_id)
        if task is not None and not task.done():
            return self.unit_jobs[unit_id]
        job_id = renderings_repo.insert_job(self.state.db, reading_unit_id=unit_id, estimate=estimate,
                                            confirmed=confirmed)
        bus = self.hub.bus(unit_id)
        bus.begin()

        async def runner() -> None:
            status = "done"
            try:
                if work is None:
                    await run_unit(self.state, unit_id, emit=bus.emit, job_id=job_id)
                else:
                    await work(bus.emit, job_id)
            except asyncio.CancelledError:
                status = "interrupted"
                raise
            except Exception as exc:  # noqa: BLE001
                status = "interrupted"
                log.exception("render job failed")
                bus.emit({"type": "job", "job_id": job_id, "status": "interrupted", "done": 0, "total": 0,
                          "spent_usd": 0, "reason": str(exc)})
            finally:
                try:
                    renderings_repo.set_job_status(self.state.db, job_id, status)
                except Exception:  # noqa: BLE001 - database may be closing
                    pass
                bus.end()

        self.unit_tasks[unit_id] = asyncio.create_task(runner())
        self.unit_jobs[unit_id] = job_id
        return job_id

    def start_chunk_work(self, unit_id: str, chunk_id: str, work: Callable[[Callable], Awaitable[Any]]) -> None:
        """Run single-chunk work (regenerate, retry, ...) with events on the unit's stream."""
        bus = self.hub.bus(unit_id)
        bus.begin()

        async def runner() -> None:
            try:
                await work(bus.emit)
            except Exception:  # noqa: BLE001
                log.exception("chunk work failed")
            finally:
                bus.end()

        self.chunk_tasks[chunk_id] = asyncio.create_task(runner())

    async def shutdown(self) -> None:
        tasks = [t for t in [*self.unit_tasks.values(), *self.chunk_tasks.values()] if not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _start_background(self, key: str, work: Callable[[Callable], Awaitable[Any]]) -> None:
    """Run non-unit work (the source repair job) with events on its own stream, keyed by ``key``."""
    bus = self.hub.bus(key)
    bus.begin()

    async def runner() -> None:
        try:
            await work(bus.emit)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("background work failed")
        finally:
            bus.end()

    self.chunk_tasks[key] = asyncio.create_task(runner())


JobManager.start_background = _start_background
