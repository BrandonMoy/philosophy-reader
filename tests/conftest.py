"""Shared test fixtures.

- An autouse socket guard blocks every non-loopback connection, so the default suite is
  provably offline (Principle XI, VI).
- ``data_dir`` is a temp folder whose path has spaces, non-ASCII characters, and is longer
  than 260 characters (Principle XIII).
- ``app_client`` is a FastAPI TestClient with a known session token and the FakeModelClient.
"""

from __future__ import annotations

import ipaddress
import shutil
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
TEXTS = FIXTURES / "texts"
RECORDINGS = FIXTURES / "recordings"
TEST_TOKEN = "test-session-token-0123456789abcdef"
TEST_PORT = 8765


def _profile_family() -> str:
    import tomllib

    data = tomllib.loads((ROOT / "profiles" / "philosophy" / "profile.toml").read_text(encoding="utf-8"))
    return data["model"]["family"]


# Tests render with the profile's model family (offline: the newest model of that family is "<family>-5-5").
PROFILE_FAMILY = _profile_family()
TEST_MODEL = f"claude-{PROFILE_FAMILY}-5-5"


def resolved_setting() -> dict:
    return {"family": PROFILE_FAMILY, "resolved": TEST_MODEL, "resolved_at": "2026-12-01T00:00:00.000000Z",
            "previous": None}


def _is_loopback(address) -> bool:
    if isinstance(address, tuple):
        host = address[0]
    else:  # AF_UNIX or similar
        return True
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def _socket_guard(monkeypatch, request):
    """Block every non-loopback outbound connection during tests."""
    if request.node.get_closest_marker("live"):
        return
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def guarded_connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(address):
            raise OSError(f"Network access blocked in tests: {address!r}")
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(address):
            raise OSError(f"Network access blocked in tests: {address!r}")
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


def make_long_data_dir(base: Path) -> Path:
    """Create a data dir path with spaces + non-ASCII that is longer than 260 characters."""
    from philreader.config import long_path

    parts = [
        "Phänomenologie des Geistes",
        "Erster Teil – Bewußtsein " + "x" * 90,
        "Zweiter Teil – Selbstbewußtsein " + "y" * 90,
    ]
    path = base.joinpath(*parts)
    if len(str(path)) <= 260:
        path = path / ("Dritter Teil " + "z" * (270 - len(str(path))))
    long_path(path).mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def data_dir(tmp_path) -> Path:
    path = make_long_data_dir(tmp_path)
    assert len(str(path)) > 260
    return path


CONTEXT_PROMPTS = ("context_section", "context_book", "preread_contents")


def stand_in_profiles(base: Path) -> Path:
    """A copy of ``profiles/`` whose context prompts have test bodies, so no test depends on the owner's text
    (specs/004 T015). Every other file is the real one."""
    target = base / "profiles"
    shutil.copytree(ROOT / "profiles", target)
    for name in CONTEXT_PROMPTS:
        (target / "philosophy" / "prompts" / f"{name}.md").write_text(
            f"---\nid: {name}\nversion: 1.0.0\noutput_schema: context-output/1\n---\n"
            f"Test instructions for {name}. The reader is {{{{reader_baseline}}}}\n", encoding="utf-8")
    return target


@pytest.fixture(scope="session")
def profiles_dir(tmp_path_factory) -> Path:
    return stand_in_profiles(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def config(data_dir, profiles_dir):
    from philreader.config import Config

    return Config(data_dir=data_dir, port=TEST_PORT, profiles_dir=profiles_dir)


@pytest.fixture
def db(config):
    from philreader.db.connection import Database

    database = Database.open(config.db_path)
    yield database
    database.close()


@pytest.fixture
def profile(config):
    from philreader.render.profiles import load_profile

    return load_profile(config.profiles_dir, "philosophy")


@pytest.fixture
def fake_client():
    from philreader.render.client import FakeModelClient

    return FakeModelClient(RECORDINGS)


@pytest.fixture
def app(config, fake_client):
    from philreader.server.app import create_app

    from philreader.db.repo import settings as settings_repo

    application = create_app(config, model_client=fake_client, session_token=TEST_TOKEN,
                             resolve_models=False)
    settings_repo.set(application.state.pr.db, "resolved_model", resolved_setting())
    return application


@pytest.fixture
def app_client(app):
    from fastapi.testclient import TestClient

    base = f"http://127.0.0.1:{TEST_PORT}"
    with TestClient(app, base_url=base) as client:
        client.headers.update({"X-PR-Token": TEST_TOKEN, "Origin": base})
        yield client


def read_text(name: str) -> str:
    return (TEXTS / name).read_text(encoding="utf-8")


def pytest_collection_modifyitems(config, items):
    """Run Playwright UI tests last: the sync Playwright API keeps an event loop running in the
    main thread while a browser is open, which would break asyncio-based tests after it."""
    items.sort(key=lambda item: 1 if "/tests/ui/" in item.nodeid.replace("\\", "/") or item.nodeid.startswith("tests/ui/") else 0)
