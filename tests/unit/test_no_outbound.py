"""Principle VI: the browser talks only to its own origin; the server only to api.anthropic.com."""

import re
from pathlib import Path

from philreader.server.security import CSP

PKG = Path(__file__).resolve().parents[2] / "src" / "philreader"
URL_RE = re.compile(r"https?://[^\s\"'`)<>]+")
ALLOWED_SERVER_HOSTS = {"127.0.0.1", "localhost", "api.anthropic.com"}


def test_static_files_reference_no_external_url():
    for path in (PKG / "static").rglob("*"):
        if path.suffix in (".js", ".css", ".html"):
            text = path.read_text(encoding="utf-8")
            urls = URL_RE.findall(text)
            bad = [u for u in urls if not re.match(r"https?://(127\.0\.0\.1|localhost)[:/]", u)]
            assert not bad, f"{path.name} references {bad}"
            assert "@import" not in text or path.suffix != ".css" or "url(" not in text


def test_fonts_are_vendored():
    css = (PKG / "static" / "css" / "themes.css").read_text(encoding="utf-8")
    for src in re.findall(r"url\(\"?([^\")]+)\"?\)", css):
        assert not src.startswith("http"), src
        assert (PKG / "static" / "css" / src).resolve().exists(), src


def test_csp_forbids_other_origins():
    assert "connect-src 'self'" in CSP
    assert "default-src 'self'" in CSP
    assert "script-src 'self'" in CSP and "unsafe" not in CSP


def test_server_code_targets_only_the_provider():
    for path in PKG.rglob("*.py"):
        for url in URL_RE.findall(path.read_text(encoding="utf-8")):
            host = re.match(r"https?://([^/:]+)", url).group(1)
            assert host in ALLOWED_SERVER_HOSTS, f"{path.relative_to(PKG)} targets {url}"
    # No HTTP client other than the provider SDK is used by the app.
    for path in PKG.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "import requests" not in text and "urllib.request" not in text, path.name
