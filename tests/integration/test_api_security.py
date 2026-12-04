"""Transport and security rules of contracts/http-api.md (Principle XIV)."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import TEST_PORT, TEST_TOKEN

BASE = f"http://127.0.0.1:{TEST_PORT}"


@pytest.fixture
def raw(app):
    with TestClient(app, base_url=BASE) as client:
        yield client


def test_wrong_host_421(raw):
    r = raw.get("/api/health", headers={"Host": "evil.example", "X-PR-Token": TEST_TOKEN})
    assert r.status_code == 421
    r = raw.get("/", headers={"Host": "evil.example"})
    assert r.status_code == 421
    r = raw.get("/api/health", headers={"Host": "127.0.0.1:9999", "X-PR-Token": TEST_TOKEN})
    assert r.status_code == 421


def test_localhost_host_allowed(raw):
    r = raw.get("/api/health", headers={"Host": f"localhost:{TEST_PORT}", "X-PR-Token": TEST_TOKEN})
    assert r.status_code == 200


def test_foreign_origin_403(raw):
    r = raw.get("/api/health", headers={"Origin": "http://evil.example", "X-PR-Token": TEST_TOKEN})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden_origin"


def test_state_change_needs_origin_or_same_origin_fetch(raw):
    body = {"font_size": 20}
    r = raw.patch("/api/settings", json=body, headers={"X-PR-Token": TEST_TOKEN})
    assert r.status_code == 403
    r = raw.patch("/api/settings", json=body,
                  headers={"X-PR-Token": TEST_TOKEN, "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = raw.patch("/api/settings", json=body,
                  headers={"X-PR-Token": TEST_TOKEN, "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200
    r = raw.patch("/api/settings", json=body, headers={"X-PR-Token": TEST_TOKEN, "Origin": BASE})
    assert r.status_code == 200
    r = raw.patch("/api/settings", json=body,
                  headers={"X-PR-Token": TEST_TOKEN, "Origin": f"http://localhost:{TEST_PORT}"})
    assert r.status_code == 200


def test_api_requires_token(raw):
    r = raw.get("/api/health")
    assert r.status_code == 401
    body = r.json()
    assert set(body["error"]) == {"code", "message", "retryable"}
    assert body["error"]["retryable"] is False
    r = raw.get("/api/health", headers={"X-PR-Token": "wrong"})
    assert r.status_code == 401


def test_shell_and_static_need_no_token(raw):
    r = raw.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    r = raw.get("/static/css/reader.css")
    assert r.status_code == 200


def test_security_headers_and_no_cors(raw):
    for path, headers in [("/", {}), ("/static/js/api.js", {}),
                          ("/api/health", {"X-PR-Token": TEST_TOKEN}),
                          ("/api/health", {}),
                          ("/api/health", {"Origin": "http://evil.example"})]:
        r = raw.get(path, headers=headers)
        csp = r.headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "connect-src 'self'" in csp
        assert "script-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert not any(k.lower().startswith("access-control-allow") for k in r.headers)
        if path.startswith("/api/"):
            assert r.headers["cache-control"] == "no-store"
    r = raw.options("/api/health", headers={"Origin": BASE, "Access-Control-Request-Method": "GET"})
    assert not any(k.lower().startswith("access-control-allow") for k in r.headers)


def test_error_shape_for_unknown_api_route(app_client):
    r = app_client.get("/api/does-not-exist")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "not_found" and isinstance(err["message"], str)


def test_health_never_contains_key(app_client):
    r = app_client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body) >= {"key_configured", "online", "model"}
    assert "sk-ant" not in r.text


def test_startup_refuses_non_loopback_bind(config, fake_client):
    from philreader.config import Config
    from philreader.server.app import create_app

    bad = Config(data_dir=config.data_dir, host="0.0.0.0")
    with pytest.raises(ValueError):
        create_app(bad, model_client=fake_client, session_token=TEST_TOKEN, resolve_models=False)
