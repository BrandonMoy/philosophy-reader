"""Untrusted source and model text is shown literally and executes nothing (Principle XIV)."""

import pytest

from tests.ui.conftest import render_unit, seed_text_document, set_settings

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
    for row in range(page.locator(".cell.source").count()):
        page.locator(f'.cell.source[data-row="{row}"]').hover()
        if page.locator(".bg-marker").count():
            break
    page.locator(".bg-marker").first.click()
    page.wait_for_selector("#side-panel:not([hidden]) .background-note")
    assert "<script>" in page.locator(".background-note").text_content()
    assert page.locator("#side-panel script, #side-panel img").count() == 0
    page.goto(page.url.split("#")[0] + "#/library")
    page.wait_for_selector(".doc-list")
    assert page.locator(".doc-list img").count() == 0
    assert page.evaluate("() => window.__pwned") is None
    assert page.errors == []


EVIL_NOTE = "<img src=x onerror=\"window.__pwned=12\"> note"
EVIL_ROLE = "<script>window.__pwned=13</script> role"
EVIL_LAYER = "<img src=x onerror=\"window.__pwned=14\"> <a href=\"javascript:window.__pwned=15\">layer</a>"


@pytest.fixture(scope="module")
def evil_focus_unit(live_server):
    def responder(req):
        kind = req.meta.get("kind")
        if kind == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1"]}], "glossary": [],
                    "blocks": [{"block": "p1", "role_note": "r", "background_topic": None}]}
        if kind in ("render", "render_feedback"):
            return {"chunks": [{"chunk": "c1.1", "terms": [], "role_in_paragraph": EVIL_ROLE,
                                "sentences": [{"id": "r1", "text": "A plain rendering.", "covers": ["s1.1"]}],
                                "notes": [{"kind": "term_sense", "source_sentence": "s1.1", "source": "<b>word</b>",
                                           "text": EVIL_NOTE, "disputed": False, "ref_hint": ""}]}]}
        if kind == "context_section":
            return {"text": EVIL_LAYER}
        return None

    live_server.client.responders.insert(0, responder)
    doc = seed_text_document(live_server, "Markup in notes", "The <b>word</b> is only a word here.")
    render_unit(live_server, doc["reading_unit_id"])
    yield doc["reading_unit_id"]
    live_server.client.responders.remove(responder)


def test_note_role_and_context_text_are_literal(page, live_server, evil_focus_unit):
    set_settings(live_server, reader_layout="focus", last_position=None, focus__open_levels=[],
                 overlays={"notes": True}, context__auto_limit_usd=0, context__prefetch=False)
    try:
        page.emulate_media(reduced_motion="reduce")
        page.reload()
        page.wait_for_selector("body[data-ready='1']")
        page.goto(page.url.split("#")[0] + f"#/units/{evil_focus_unit}")
        page.wait_for_selector(".sentence.active")
        panel = page.locator("#focus-panel")
        assert EVIL_NOTE in panel.locator(".note-text").text_content()
        page.keyboard.press("z")
        panel.locator(".context-level[data-level='paragraph'] .context-text").wait_for()
        assert EVIL_ROLE in panel.locator(".context-level[data-level='paragraph']").text_content()
        page.keyboard.press("z")
        panel.locator("button.context-load").click()
        section = panel.locator(".context-level[data-level='section']")
        section.locator(".context-text").wait_for()
        assert EVIL_LAYER in section.text_content()
        assert page.locator("#focus-panel img, #focus-panel script, #focus-panel a, .focus-grid b").count() == 0
        assert page.evaluate("() => window.__pwned") is None
        assert page.errors == []
    finally:
        set_settings(live_server, focus__open_levels=[])
