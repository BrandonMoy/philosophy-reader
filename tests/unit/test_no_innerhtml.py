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


def test_repair_modules_are_covered_by_the_sink_scan():
    names = {p.name for p in JS.glob("*.js")}
    assert {"repair.js", "marks.js", "review.js", "pages.js", "checks.js"} <= names      # the scan above reads every one of them


def test_focus_view_modules_are_covered_by_the_sink_scan():
    names = {p.name for p in JS.glob("*.js")}
    assert {"focus-store.js", "focus-view.js", "focus-panel.js", "focus-notes.js", "focus-context.js"} <= names
