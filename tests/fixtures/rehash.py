"""Recompute recording keys after a prompt or request-builder change.

Run: ``uv run python -m tests.fixtures.rehash`` (add ``--check`` to only report stale files).

Each recording file is a synthetic, hand-authored scenario::

    {
      "scenario": {"type": "<registered runner>", ...inputs (fixture text, title, actions)...},
      "recordings": [
        {"step": {"kind": "preread"}, "request_hash": "...", "response": {...}},
        {"step": {"kind": "render", "chunks": ["c2.1"]}, "request_hash": "...", "response": {...}},
        ...
      ]
    }

The helper replays the scenario through the real pipeline with an offline client whose
responder serves each request from the step whose key matches the request (purpose, chunk
labels, preset, hint, variant, attempt), notes the request hash the current builders produce,
and rewrites the keys. A prompt edit therefore never requires hand-computing hashes.

Scenario runners are registered by later tasks (pre-read/chunk scenarios in T051, glossary
scenarios in T072, and so on).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

RECORDINGS = Path(__file__).parent / "recordings"
TEXTS = Path(__file__).parent / "texts"
REPO_ROOT = Path(__file__).resolve().parents[2]

ScenarioRunner = Callable[["Env", dict[str, Any]], Awaitable[None]]
SCENARIOS: dict[str, ScenarioRunner] = {}


def scenario(name: str):
    def deco(fn: ScenarioRunner) -> ScenarioRunner:
        SCENARIOS[name] = fn
        return fn
    return deco


def step_key(meta: dict[str, Any]) -> str:
    """Canonical key of a request's identifying inputs (stored as ``step`` in recordings)."""
    keep = {k: meta[k] for k in ("kind", "chunks", "preset", "hint", "variant", "attempt", "sentence", "label")
            if meta.get(k) not in (None, [], "")}
    return json.dumps(keep, sort_keys=True, ensure_ascii=False)


@dataclass
class Env:
    state: Any                     # philreader.server.app.AppState
    client: Any                    # FakeModelClient
    steps: list[dict[str, Any]]
    seen: dict[int, str] = field(default_factory=dict)  # step index -> hash
    unmatched: list[str] = field(default_factory=list)


def make_env(tmp: Path, steps: list[dict[str, Any]], model: str | None = None) -> Env:
    from philreader.config import Config
    from philreader.db.connection import Database
    from philreader.db.repo import settings as settings_repo
    from philreader.render.cache import request_hash
    from philreader.render.client import FakeModelClient
    from philreader.render.profiles import load_pricing
    from philreader.server.app import AppState

    config = Config(data_dir=tmp, profiles_dir=REPO_ROOT / "profiles")
    config.ensure_dirs()
    db = Database.open(config.db_path)
    from tests.conftest import resolved_setting

    setting = resolved_setting()
    if model:
        setting["resolved"] = model
    settings_repo.set(db, "resolved_model", setting)
    client = FakeModelClient()
    env = Env(state=None, client=client, steps=steps)

    def responder(req):
        key = step_key(req.meta)
        for i, s in enumerate(steps):
            if step_key(s["step"]) == key and i not in env.seen:
                env.seen[i] = request_hash(req)
                return {k: v for k, v in s.items() if k not in ("step", "request_hash", "note")}
        env.unmatched.append(key)
        return None

    client.responders.append(responder)
    env.state = AppState(config=config, db=db, client=client, token="rehash",
                         pricing=load_pricing(config.profiles_dir))
    return env


async def replay(path: Path) -> tuple[dict[str, Any], list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    sc = data["scenario"]
    runner = SCENARIOS.get(sc["type"])
    if runner is None:
        return data, [f"{path.name}: no scenario runner registered for type {sc['type']!r}"]
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        env = make_env(Path(tmp), data["recordings"], sc.get("model"))
        try:
            await runner(env, sc)
        finally:
            env.state.db.close()
    for i, rec in enumerate(data["recordings"]):
        if i in env.seen:
            rec["request_hash"] = env.seen[i]
        else:
            problems.append(f"{path.name}: step {i} {step_key(rec['step'])} was never requested")
    for key in env.unmatched:
        problems.append(f"{path.name}: request {key} has no recorded step")
    return data, problems


def run(check: bool = False, paths: list[Path] | None = None) -> tuple[list[str], list[str]]:
    """Returns (stale_files, problems)."""
    _register_all()
    stale, problems = [], []
    for path in paths or sorted(p for p in RECORDINGS.glob("*.json") if not p.name.startswith("repair_")):  # repair_*.json are plain cases
        original = path.read_text(encoding="utf-8")
        data, probs = asyncio.run(replay(path))
        problems.extend(probs)
        updated = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        if json.loads(updated) != json.loads(original):
            stale.append(path.name)
            if not check:
                path.write_text(updated, encoding="utf-8")
    return stale, problems


def _register_all() -> None:
    # Scenario modules register themselves on import.
    import tests.fixtures.scenarios  # noqa: F401


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="only report stale files")
    args = ap.parse_args(argv)
    stale, problems = run(check=args.check)
    for p in problems:
        print("problem:", p, file=sys.stderr)
    if args.check:
        for s in stale:
            print("stale:", s)
        return 1 if (stale or problems) else 0
    print(f"rehashed {len(stale)} file(s)" + (f": {', '.join(stale)}" if stale else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    # Run through the importable module so scenario runners register in the same registry.
    from tests.fixtures import rehash as _module

    raise SystemExit(_module.main())
