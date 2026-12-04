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


@action("edit_glossary")
async def edit_glossary(env: Env, unit_id: str, a: dict[str, Any]) -> None:
    from philreader.db.repo import units as units_repo
    from philreader.glossary import service

    doc_id = units_repo.get_unit(env.state.db, unit_id)["document_id"]
    entry = next(e for e in service.current_entries(env.state.db, doc_id) if e["term"] == a["term"])
    service.edit_entry(env.state.db, entry["entry_id"],
                       **{k: v for k, v in a.items() if k in ("rendered_as", "gloss", "surface_forms")})


@action("regenerate")
async def regenerate(env: Env, unit_id: str, a: dict[str, Any]) -> None:
    from philreader.render.chunk_render import regenerate as regen
    from philreader.render.prompts import UnitContext

    uc = UnitContext.load(env.state.db, unit_id)
    chunk = uc.chunk_by_label(a["chunk"])
    await regen(env.state, chunk["id"], emit=lambda ev: None, preset=a.get("preset"), hint=a.get("hint"))


@action("regenerate_sentence")
async def regenerate_sentence(env: Env, unit_id: str, a: dict[str, Any]) -> None:
    from philreader.db.repo import renderings as renderings_repo
    from philreader.render.chunk_render import regenerate_sentence as regen_sentence
    from philreader.render.prompts import UnitContext

    uc = UnitContext.load(env.state.db, unit_id)
    chunk = uc.chunk_by_label(a["chunk"])
    version = renderings_repo.version_detail(env.state.db, chunk["shown_version_id"])
    await regen_sentence(env.state, chunk["id"], version["sentences"][a["sentence"]]["id"], emit=lambda ev: None,
                         preset=a.get("preset"), hint=a.get("hint"))


@action("background")
async def background(env: Env, unit_id: str, a: dict[str, Any]) -> None:
    from philreader.render import background as bg
    from philreader.render.prompts import UnitContext

    uc = UnitContext.load(env.state.db, unit_id)
    await bg.get_or_create(env.state, uc.chunk_by_label(a["chunk"])["id"])
