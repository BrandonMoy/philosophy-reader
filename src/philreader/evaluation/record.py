"""`philreader record <scenario>`: replace a test scenario's synthetic responses with real model output.

Live and metered. The scenario (tests/fixtures/recordings/<scenario>.json) is replayed through the
real pipeline with the Anthropic client; every response is captured by its step key, keyed by
request hash, scrubbed of credentials, and written back. A recording that still matches a secret
pattern after scrubbing is refused.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from philreader import secrets as prsecrets
from philreader.config import REPO_ROOT
from philreader.render.client import AnthropicClient, ModelError, ModelRequest


class RecordingClient:
    def __init__(self, inner):
        self.inner = inner
        self.captured: list[dict] = []

    async def stream(self, request: ModelRequest, on_text=None):
        from philreader.render.cache import request_hash

        result = await self.inner.stream(request, on_text)
        self.captured.append({"meta": dict(request.meta), "request_hash": request_hash(request),
                              "response": result.data, "usage": result.usage, "stop_reason": result.stop_reason,
                              "model_served": result.model_served})
        return result

    async def list_models(self):
        return await self.inner.list_models()


def run(args) -> int:
    if not prsecrets.has_api_key():
        print("No API key is stored. Run `uv run philreader set-key` first.", file=sys.stderr)
        return 2
    sys.path.insert(0, str(REPO_ROOT))
    from tests.fixtures import rehash

    rehash._register_all()
    path = rehash.RECORDINGS / (args.scenario if args.scenario.endswith(".json") else f"{args.scenario}.json")
    if not path.exists():
        print(f"No scenario file {path}", file=sys.stderr)
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    print(f"Recording {path.name}: {len(data['recordings'])} model calls (live, metered; Opus-family rendering of a "
          f"short excerpt usually costs well under $1).")
    if not args.yes and input("Proceed? [y/N] ").strip().lower() not in ("y", "yes"):
        return 3
    client = RecordingClient(AnthropicClient())

    async def go():
        with tempfile.TemporaryDirectory() as tmp:
            env = rehash.make_env(Path(tmp), [], data["scenario"].get("model", "claude-opus-5-5"))
            env.client.responders.clear()
            env.state.client = client
            await env.state.resolver().resolve()
            try:
                await rehash.SCENARIOS[data["scenario"]["type"]](env, data["scenario"])
            finally:
                env.state.db.close()

    try:
        asyncio.run(go())
    except ModelError as err:
        print(err.message, file=sys.stderr)
        return 1
    recs = [{"step": {k: v for k, v in c["meta"].items()}, "request_hash": c["request_hash"],
             "response": c["response"], "usage": c["usage"], "stop_reason": c["stop_reason"],
             "model_served": c["model_served"]} for c in client.captured]
    data["recordings"] = recs
    data["scenario"]["note"] = "Recorded from the live model with `philreader record`."
    text = prsecrets.redact(json.dumps(data, ensure_ascii=False, indent=2)) + "\n"
    if prsecrets.contains_secret(text):
        print("Refusing to write: the recording still matches a secret pattern.", file=sys.stderr)
        return 1
    path.write_text(text, encoding="utf-8")
    print(f"Wrote {len(recs)} recordings to {path}. Run `uv run pytest` to check them.")
    return 0
