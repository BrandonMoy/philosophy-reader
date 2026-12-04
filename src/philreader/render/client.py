"""Model-provider clients (research R8).

``ModelClient`` is the one seam to the provider: a streaming structured-output call that
yields text deltas and returns the final JSON, usage, stop reason, and the model that served
it. ``AnthropicClient`` talks to the API; ``FakeModelClient`` replays recordings offline.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Protocol

from philreader.secrets import get_api_key, redact

FALLBACK_BETA = "server-side-fallback-2026-07-01"

TextCallback = Callable[[str], Awaitable[None] | None]


@dataclass
class ModelRequest:
    purpose: str
    model_family: str
    model_resolved: str
    prompt_id: str
    prompt_version: str
    profile_id: str
    profile_version: str
    params: dict[str, Any]
    system: str
    messages: list[dict[str, Any]]
    output_schema: dict[str, Any] | None = None
    input_hashes: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)  # not sent, not hashed (e.g. chunk labels)

    def with_model(self, model: str) -> "ModelRequest":
        from dataclasses import replace
        return replace(self, model_resolved=model)


@dataclass
class ModelResult:
    text: str
    data: Any
    usage: dict[str, int]
    stop_reason: str | None
    model_served: str | None


PLAIN_MESSAGES = {
    "auth": "The API key was rejected. Run `uv run philreader set-key` to store a valid key.",
    "no_key": "No API key is stored. Run `uv run philreader set-key` first.",
    "offline": "This needs an internet connection; everything already rendered is still readable.",
    "refusal": "The model declined to render this passage.",
    "max_tokens": "The rendering was cut off because it ran past the output limit.",
    "rate_limited": "The provider is busy (rate limited). Try again in a minute.",
    "server": "The provider had a temporary error. Try again.",
    "invalid_request": "The provider rejected the request.",
    "invalid_output": "The model returned output that could not be read as JSON.",
    "no_recording": "No recorded response exists for this request (offline test client).",
}


class ModelError(Exception):
    def __init__(self, kind: str, message: str | None = None, *, retryable: bool | None = None,
                 result: ModelResult | None = None, detail: str | None = None):
        self.kind = kind
        self.message = message or PLAIN_MESSAGES.get(kind, "The model call failed.")
        self.retryable = kind in {"offline", "rate_limited", "server", "refusal", "max_tokens",
                                  "invalid_output"} if retryable is None else retryable
        self.result = result
        self.detail = redact(detail) if detail else None
        super().__init__(self.message)


class ModelClient(Protocol):
    async def stream(self, request: ModelRequest, on_text: TextCallback | None = None) -> ModelResult: ...

    async def list_models(self) -> list[dict[str, Any]]: ...


async def _emit(cb: TextCallback | None, text: str) -> None:
    if cb is None:
        return
    r = cb(text)
    if inspect.isawaitable(r):
        await r


def build_api_kwargs(req: ModelRequest) -> dict[str, Any]:
    output_config: dict[str, Any] = {"effort": req.params.get("effort", "medium")}
    if req.output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": req.output_schema}
    kwargs: dict[str, Any] = {
        "model": req.model_resolved,
        "max_tokens": int(req.params.get("max_tokens", 16000)),
        "system": req.system,
        "messages": req.messages,
        "thinking": {"type": "adaptive"},
        "output_config": output_config,
    }
    fallbacks = req.params.get("fallbacks", "default")
    if fallbacks and fallbacks != "none":
        kwargs["fallbacks"] = fallbacks
        kwargs["betas"] = [FALLBACK_BETA]
    return kwargs


def _usage_dict(usage: Any) -> dict[str, int]:
    def g(name):
        return int(getattr(usage, name, 0) or 0)
    return {
        "input_tokens": g("input_tokens"),
        "output_tokens": g("output_tokens"),
        "cache_creation_input_tokens": g("cache_creation_input_tokens"),
        "cache_read_input_tokens": g("cache_read_input_tokens"),
    }


def _parse_json(text: str, result_kwargs: dict[str, Any]) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelError("invalid_output", result=ModelResult(data=None, **result_kwargs), detail=str(exc)) from exc


class AnthropicClient:
    """Server-side client. The key comes from Credential Manager and never leaves this process."""

    def __init__(self, key_provider: Callable[[], str | None] = get_api_key, max_retries: int = 2):
        self._key_provider = key_provider
        self._max_retries = max_retries
        self._client = None
        self._key = None

    def _sdk(self):
        import anthropic

        key = self._key_provider()
        if not key:
            raise ModelError("no_key", retryable=False)
        if self._client is None or key != self._key:
            self._client = anthropic.AsyncAnthropic(api_key=key, max_retries=self._max_retries)
            self._key = key
        return self._client

    def _map_error(self, exc: Exception) -> ModelError:
        import anthropic

        if isinstance(exc, ModelError):
            return exc
        if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
            return ModelError("auth", retryable=False, detail=str(exc))
        if isinstance(exc, anthropic.BadRequestError):
            return ModelError("invalid_request", f"The provider rejected the request: {redact(str(exc))[:300]}",
                              retryable=False, detail=str(exc))
        if isinstance(exc, anthropic.RateLimitError):
            return ModelError("rate_limited", detail=str(exc))
        if isinstance(exc, anthropic.APIConnectionError):  # includes APITimeoutError
            return ModelError("offline", detail=str(exc))
        if isinstance(exc, anthropic.APIStatusError):
            return ModelError("server", detail=str(exc))
        return ModelError("server", f"Unexpected error: {redact(str(exc))[:300]}", detail=str(exc))

    async def stream(self, request: ModelRequest, on_text: TextCallback | None = None) -> ModelResult:
        kwargs = build_api_kwargs(request)
        try:
            sdk = self._sdk()
            api = sdk.beta.messages if "betas" in kwargs else sdk.messages
            async with api.stream(**kwargs) as stream:
                async for text in stream.text_stream:
                    await _emit(on_text, text)
                message = await stream.get_final_message()
        except Exception as exc:  # noqa: BLE001 - mapped to plain-language errors
            raise self._map_error(exc) from exc
        text = "".join(getattr(b, "text", "") for b in message.content if getattr(b, "type", "") == "text")
        common = dict(text=text, usage=_usage_dict(message.usage), stop_reason=message.stop_reason,
                      model_served=getattr(message, "model", None))
        if message.stop_reason == "refusal":
            raise ModelError("refusal", result=ModelResult(data=None, **common))
        if message.stop_reason == "max_tokens":
            raise ModelError("max_tokens", result=ModelResult(data=None, **common))
        return ModelResult(data=_parse_json(text, common), **common)

    async def list_models(self) -> list[dict[str, Any]]:
        try:
            sdk = self._sdk()
            out = []
            async for m in sdk.models.list():
                created = m.created_at.isoformat() if hasattr(m.created_at, "isoformat") else str(m.created_at)
                out.append({"id": m.id, "created_at": created})
            return out
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc) from exc


class FakeModelClient:
    """Offline client that replays JSON recordings keyed by request hash.

    A recording file holds ``{"request_hash", "scenario", "response", "stop_reason", "usage",
    "model_served"}`` (or ``"error": {"kind", "message"}``). Tests may also register
    ``responders`` (callables ``request -> dict | None``) for dynamic responses.
    """

    def __init__(self, recordings_dir: Path | str | None = None, *, chunk_size: int = 48,
                 delay: float = 0.0):
        self.recordings: dict[str, dict[str, Any]] = {}
        self.responders: list[Callable[[ModelRequest], dict[str, Any] | None]] = []
        self.requests: list[ModelRequest] = []
        self.models = [{"id": "claude-opus-5-5", "created_at": "2026-09-01T00:00:00+00:00"},
                       {"id": "claude-sonnet-5-5", "created_at": "2026-09-01T00:00:00+00:00"},
                       {"id": "claude-haiku-5-5", "created_at": "2026-09-01T00:00:00+00:00"}]
        self.offline = False
        self.chunk_size = chunk_size
        self.delay = delay
        self.gate: asyncio.Event | None = None  # tests can pause streaming
        self.hold_chunks: set[str] = set()  # requests touching these chunk labels never finish
        self.events: list[tuple[str, str]] = []  # ("start" | "first_token" | "end", step key)
        if recordings_dir is not None:
            self.load_dir(Path(recordings_dir))

    def load_dir(self, directory: Path) -> None:
        for path in sorted(directory.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else data.get("recordings", [data])
            for rec in items:
                if rec.get("request_hash"):
                    self.recordings[rec["request_hash"]] = rec

    def add(self, request_hash: str, response: Any, **extra: Any) -> None:
        self.recordings[request_hash] = {"request_hash": request_hash, "response": response, **extra}

    def _find(self, request: ModelRequest) -> dict[str, Any] | None:
        for responder in self.responders:
            rec = responder(request)
            if rec is not None:
                return rec if ("response" in rec or "error" in rec) else {"response": rec}
        from philreader.render.cache import request_hash

        return self.recordings.get(request_hash(request))

    async def stream(self, request: ModelRequest, on_text: TextCallback | None = None) -> ModelResult:
        self.requests.append(request)
        if self.offline:
            raise ModelError("offline")
        rec = self._find(request)
        if rec is None:
            from philreader.render.cache import request_hash

            raise ModelError("no_recording", f"No recording for request hash {request_hash(request)} "
                             f"({request.purpose}); run `uv run python -m tests.fixtures.rehash`.",
                             retryable=False)
        if "error" in rec:
            err = rec["error"]
            raise ModelError(err["kind"], err.get("message"),
                             result=ModelResult(text="", data=None, usage=rec.get("usage", {}),
                                                stop_reason=rec.get("stop_reason"),
                                                model_served=rec.get("model_served")))
        key = json.dumps({k: v for k, v in request.meta.items()}, sort_keys=True, ensure_ascii=False)
        self.events.append(("start", key))
        text = rec["response"] if isinstance(rec["response"], str) else json.dumps(rec["response"], ensure_ascii=False)
        for i in range(0, len(text), self.chunk_size):
            if self.gate is not None:
                await self.gate.wait()
            await _emit(on_text, text[i:i + self.chunk_size])
            if i == 0:
                self.events.append(("first_token", key))
                if self.hold_chunks & set(request.meta.get("chunks") or []):
                    await asyncio.Event().wait()  # held until cancelled
            if self.delay:
                await asyncio.sleep(self.delay)
            else:
                await asyncio.sleep(0)
        self.events.append(("end", key))
        usage = rec.get("usage") or {"input_tokens": max(1, sum(len(json.dumps(m)) for m in request.messages) // 4),
                                     "output_tokens": max(1, len(text) // 4),
                                     "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        common = dict(text=text, usage=usage, stop_reason=rec.get("stop_reason", "end_turn"),
                      model_served=rec.get("model_served", request.model_resolved))
        if common["stop_reason"] in ("refusal", "max_tokens"):
            raise ModelError(common["stop_reason"], result=ModelResult(data=None, **common))
        return ModelResult(data=_parse_json(text, common), **common)

    async def list_models(self) -> list[dict[str, Any]]:
        if self.offline:
            raise ModelError("offline")
        return list(self.models)
