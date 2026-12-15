"""Playwright UI fixtures: the real app on a free loopback port with the FakeModelClient.

Runs offline: the browser only talks to 127.0.0.1. Install the browser once with
``uv run playwright install chromium``.
"""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path

import httpx
import pytest

from tests.conftest import RECORDINGS, make_long_data_dir, resolved_setting

UI_TOKEN = "ui-test-token-abcdefghijklmnopqrstuvwxyz"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LiveServer:
    def __init__(self, data_dir: Path, profiles_dir: Path):
        import uvicorn

        from philreader.config import Config
        from philreader.render.client import FakeModelClient
        from philreader.server.app import create_app

        self.port = _free_port()
        self.config = Config(data_dir=data_dir, port=self.port, profiles_dir=profiles_dir)
        self.client = FakeModelClient(RECORDINGS)
        self.app = create_app(self.config, model_client=self.client, session_token=UI_TOKEN,
                              resolve_models=False)
        self.state = self.app.state.pr
        from philreader.db.repo import settings as settings_repo

        settings_repo.set(self.state.db, "resolved_model", resolved_setting())
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port,
                                                    log_level="warning", lifespan="on"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def url(self) -> str:
        return f"{self.base}/#t={UI_TOKEN}"

    def start(self) -> "LiveServer":
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("server did not start")
            time.sleep(0.05)
        return self

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)

    def http(self) -> httpx.Client:
        return httpx.Client(base_url=self.base, timeout=30,
                            headers={"X-PR-Token": UI_TOKEN, "Origin": self.base})


@pytest.fixture(scope="session")
def live_server(tmp_path_factory, profiles_dir):
    srv = LiveServer(make_long_data_dir(tmp_path_factory.mktemp("ui")), profiles_dir).start()
    yield srv
    srv.stop()


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def set_settings(server: LiveServer, **values) -> None:
    """``focus__dim_sentence=0.5`` stands for the key ``focus.dim_sentence``."""
    with server.http() as h:
        h.patch("/api/settings", json={k.replace("__", "."): v for k, v in values.items()}).raise_for_status()


@pytest.fixture
def page(browser, live_server):
    # These tests exercise the side-by-side view; the focus view (spec 004) is what opens by default.
    set_settings(live_server, reader_layout="side_by_side")
    context = browser.new_context(viewport={"width": 1600, "height": 1000})
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(live_server.url)
    pg.wait_for_selector("body[data-ready='1']")
    pg.errors = errors  # type: ignore[attr-defined]
    yield pg
    context.close()


def seed_text_document(server: LiveServer, title: str, text: str) -> dict:
    with server.http() as h:
        r = h.post("/api/documents/text", json={"title": title, "text": text})
        r.raise_for_status()
        return r.json()


def render_unit(server: LiveServer, unit_id: str, timeout: float = 30) -> dict:
    """Estimate, confirm, render with the fake client, and wait until the job finishes."""
    with server.http() as h:
        est = h.post(f"/api/units/{unit_id}/render/estimate", json={"scope": "unit"}).json()
        r = h.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
        assert r.status_code in (202, 200), r.text
        deadline = time.time() + timeout
        while time.time() < deadline:
            unit = h.get(f"/api/units/{unit_id}").json()
            if all(row["status"] in ("ready", "failed") for row in unit["rows"]):
                return unit
            time.sleep(0.1)
    raise TimeoutError("render did not finish")


def wait_until(page, expression: str, timeout: float = 5.0) -> None:
    """Poll a JS expression with page.evaluate (wait_for_function needs eval, which the app's CSP forbids)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.evaluate(f"() => !!({expression})"):
            return
        time.sleep(0.03)
    raise AssertionError(f"timed out waiting for: {expression}")
