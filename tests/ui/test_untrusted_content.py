"""Untrusted source and model text is shown literally and executes nothing (Principle XIV)."""

import pytest

from tests.ui.conftest import render_unit, seed_text_document

pytestmark = pytest.mark.ui

EVIL_SOURCE = ("A <script>window.__pwned = 1</script> claim with <img src=x onerror=\"window.__pwned=2\"> "
               "and <a href=\"javascript:window.__pwned=3\">a link</a> in it.")
EVIL_RENDER = "Rendered <img src=x onerror=\"window.__pwned=4\"> and <b>bold</b> <script>window.__pwned=5</script>."
EVIL_GLOSS = "<img src=x onerror=\"window.__pwned=6\"> gloss"


@pytest.fixture(scope="module")
def evil_unit(live_server):
    def responder(req):
        text = " ".join(c.get("text", "") for m in req.messages for c in m["content"])
        if "__pwned = 1" not in text:
            return None
        kind = req.meta.get("kind")
        if kind == "preread":
            return {"outline": [{"heading": "<script>x</script>", "summary": "<b>s</b>", "blocks": ["p1"]}],
                    "glossary": [{"term": "claim", "surface_forms": ["claim"], "rendered_as": "claim",
                                  "gloss": EVIL_GLOSS}],
                    "blocks": [{"block": "p1", "role_note": "<img src=x onerror=\"window.__pwned=7\">",
                                "background_topic": "<script>window.__pwned=8</script>"}]}
        if kind == "render":
            return {"chunks": [{"chunk": "c1.1", "sentences": [
                {"id": "r1", "text": f"{EVIL_RENDER} A claim.", "covers": ["s1.1"]}],
                "terms": [{"entry": "g1", "rendered_sentence": "r1", "rendered": "claim", "source_sentence": "s1.1",
                           "source": "claim"}]}]}
        if kind == "background":
            return {"text": "<script>window.__pwned=9</script><img src=x onerror=\"window.__pwned=10\">"}
        return None

    live_server.client.responders.append(responder)
    doc = seed_text_document(live_server, "<img src=x onerror=\"window.__pwned=11\">", EVIL_SOURCE)
    render_unit(live_server, doc["reading_unit_id"])
    return doc["reading_unit_id"]


def test_everything_literal_nothing_executes(page, evil_unit):
    page.goto(page.url.split("#")[0] + f"#/units/{evil_unit}")
    page.wait_for_selector(".reader-grid .row-ready")
    grid = page.locator(".reader-grid")
    assert "<script>window.__pwned = 1</script>" in grid.locator(".cell.source").text_content()
    assert "<img src=x onerror=\"window.__pwned=4\">" in grid.locator(".cell.rendering").text_content()
    assert "<img src=x" in page.locator(".role-note").text_content()
    assert grid.locator("img, script, a[href^='javascript'], b").count() == 0
    assert page.locator(".unit-header img, .unit-header script").count() == 0
    page.locator(".cell.rendering .term").first.click()
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    assert EVIL_GLOSS in page.locator("#side-panel").text_content()
    assert page.locator("#side-panel img:not(.page-image), #side-panel script").count() == 0
    page.keyboard.press("Escape")
    page.locator(".bg-marker").first.click()
    page.wait_for_selector("#side-panel:not([hidden]) .background-note")
    assert "<script>" in page.locator(".background-note").text_content()
    assert page.locator("#side-panel script, #side-panel img").count() == 0
    page.goto(page.url.split("#")[0] + "#/library")
    page.wait_for_selector(".doc-list")
    assert page.locator(".doc-list img").count() == 0
    assert page.evaluate("() => window.__pwned") is None
    assert page.errors == []
