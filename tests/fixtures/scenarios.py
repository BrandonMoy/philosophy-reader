"""Scenario runners for tests/fixtures/rehash.py (registered on import), plus helpers that
tests use to load the same scenario inputs.

Runners drive the real services, so the requests they produce are exactly the requests the
app makes. Later tasks add runners here: glossary-bearing scenarios (T072), regeneration
(US4), and background notes (US7).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.fixtures.rehash import RECORDINGS, TEXTS, Env, scenario


def load(name: str) -> dict[str, Any]:
    return json.loads((RECORDINGS / name).read_text(encoding="utf-8"))


def scenario_text(sc: dict[str, Any]) -> str:
    paras = (TEXTS / sc["text"]).read_text(encoding="utf-8").strip().split("\n\n")
    if "paragraphs" in sc:
        paras = [paras[i] for i in sc["paragraphs"]]
    return "\n\n".join(paras)


async def import_scenario(env: Env, sc: dict[str, Any]) -> str:
    from philreader.ingest.text_import import import_text

    res = import_text(env.state.db, env.state.profile(), title=sc["title"], text=scenario_text(sc))
    return res.reading_unit_ids[0]


@scenario("render_unit")
async def render_unit(env: Env, sc: dict[str, Any]) -> None:
    """Import the text and render the whole unit (pre-read + every chunk)."""
    from philreader.render.jobs import run_unit

    unit_id = await import_scenario(env, sc)
    await run_unit(env.state, unit_id)
    for action in sc.get("actions", []):
        await ACTIONS[action["action"]](env, unit_id, action)


ACTIONS: dict[str, Any] = {}


def action(name: str):
    def deco(fn):
        ACTIONS[name] = fn
        return fn
    return deco


def _ensure_path(p: Path) -> Path:
    return p
