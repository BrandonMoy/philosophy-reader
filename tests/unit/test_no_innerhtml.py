"""Principle XIV: source and model text never reach the DOM as HTML."""

import re
from pathlib import Path

JS = Path(__file__).resolve().parents[2] / "src" / "philreader" / "static" / "js"
FORBIDDEN = re.compile(r"\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment|"
                       r"DOMParser|eval\s*\(|new\s+Function)")


def test_no_html_sinks_in_static_js():
    for path in JS.glob("*.js"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            code = line.split("//", 1)[0]  # comments may name the sinks they avoid
            assert not FORBIDDEN.search(code), f"{path.name}:{n}: {line.strip()}"


def test_no_inline_handlers_or_styles_in_html():
    html = (JS.parent / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"\son\w+=", html)
    assert "<script>" not in html and "style=" not in html
