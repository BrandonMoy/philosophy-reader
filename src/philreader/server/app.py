"""FastAPI app factory: one process, loopback only (research R2, R13)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets as std_secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from philreader import secrets as prsecrets
from philreader.config import Config, check_bind_host
from philreader.db.connection import Database
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.client import AnthropicClient, ModelClient
from philreader.render.models import ModelResolver
from philreader.render.profiles import Profile, load_pricing, load_profile
from philreader.server.security import SecurityMiddleware, error_body

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
log = logging.getLogger("philreader")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retryable: bool = False, **extra: Any):
        self.status, self.code, self.message, self.retryable, self.extra = status, code, message, retryable, extra
        super().__init__(message)


@dataclass
class AppState:
    config: Config
    db: Database
    client: ModelClient
    token: str
    pricing: dict[str, Any]
    profiles: dict[str, Profile] = field(default_factory=dict)
    resolvers: dict[str, ModelResolver] = field(default_factory=dict)
    key_check: Callable[[], bool] = prsecrets.has_api_key
    online: bool | None = None
    services: dict[str, Any] = field(default_factory=dict)

    def profile(self, profile_id: str | None = None) -> Profile:
        pid = profile_id or self.config.default_profile
        if pid not in self.profiles:
            self.profiles[pid] = load_profile(self.config.profiles_dir, pid)
        return self.profiles[pid]

    def resolver(self, profile_id: str | None = None) -> ModelResolver:
        prof = self.profile(profile_id)
        key = f"{prof.id}:{prof.model.family}:{prof.model.pin}"
        if key not in self.resolvers:
            self.resolvers[key] = ModelResolver(self.db, self.client, prof.model)
        return self.resolvers[key]


def get_state(request: Request) -> AppState:
    return request.app.state.pr


def create_app(config: Config | None = None, *, model_client: ModelClient | None = None,
               session_token: str | None = None, resolve_models: bool = True) -> FastAPI:
    config = config or Config()
    check_bind_host(config.host)
    prsecrets.install_redaction()
    config.ensure_dirs()
    db = Database.open(config.db_path)
    token = session_token or std_secrets.token_urlsafe(32)
    state = AppState(config=config, db=db, client=model_client or AnthropicClient(), token=token,
                     pricing=load_pricing(config.profiles_dir))

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        from philreader.render.jobs import JobManager

        from philreader.db.repo import calls as calls_repo
        from philreader.render.cost import EstimateStore

        chunks_repo.reset_inflight(db)
        renderings_repo.interrupt_running_jobs(db)
        calls_repo.finalize_interrupted(db)
        state.services.setdefault("estimates", EstimateStore())
        state.services["jobs"] = JobManager(state)
        tasks: list[asyncio.Task] = []
        if resolve_models:
            tasks.append(asyncio.create_task(_resolve_loop(state)))
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            await state.services["jobs"].shutdown()
            db.close()

    app = FastAPI(title="Philosophy Reader", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.pr = state

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        body = error_body(exc.code, exc.message, exc.retryable)
        body["error"].update(exc.extra)
        return JSONResponse(body, status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        message = {404: "Not found.", 405: "Method not allowed."}.get(exc.status_code, str(exc.detail))
        return JSONResponse(error_body(code, message), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return JSONResponse(error_body("invalid_request", f"Invalid request: {where} {first.get('msg', '')}".strip()),
                            status_code=422)

    from philreader.server import (routes_context, routes_documents, routes_glossary, routes_reading, routes_rendering,
                                   routes_repair, routes_settings)

    for module in (routes_settings, routes_documents, routes_reading, routes_rendering, routes_glossary,
                   routes_repair, routes_context):
        app.include_router(module.router)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    app.add_middleware(SecurityMiddleware, allowed_hosts=config.allowed_hosts,
                       allowed_origins=config.allowed_origins, token=token)
    return app


async def _resolve_loop(state: AppState) -> None:
    while True:
        try:
            resolver = state.resolver()
            if resolver.due() or resolver.current() is None:
                await resolver.resolve()
                state.online = True if resolver.current() else state.online
        except Exception:  # noqa: BLE001 - background refresh never crashes the app
            log.exception("model resolution failed")
        await asyncio.sleep(3600)
