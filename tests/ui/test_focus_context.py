"""Context levels beside the focus view (specs/004 US3, contracts/ui-focus-view.md panel item 3)."""

import itertools

import pytest

from philreader.db.repo import units as units_repo
from tests.ui.conftest import render_unit, seed_text_document, set_settings, wait_until

pytestmark = pytest.mark.ui

counter = itertools.count(1)
DEFAULTS = {"reader_layout": "focus", "last_position": None, "focus__open_levels": [],
            "context__prefetch": False, "context__auto_limit_usd": 0}


def seed(live_server, with_role=True) -> str:
    """A new unit each time, so no test meets another's stored layers."""
    n = next(counter)
    text = (f"The {n} clock does not measure time first. It gathers a day around its tasks. "
            f"Only later is the day {n} counted.\n\nA second paragraph {n} follows from the first.")
    doc = seed_text_document(live_server, f"Context {n}", text)

    def respond(req):
        if req.meta.get("kind") == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1", "p2"]}], "glossary": [],
                    "blocks": [{"block": f"p{i}", "role_note": "r", "background_topic": None} for i in (1, 2)]}
        if req.meta.get("kind") in ("render", "render_feedback"):
            chunks = []
            for label in req.meta["chunks"]:
                number = label[1:].split(".")[0]
                count = 3 if number == "1" else 1
                entry = {"chunk": label, "terms": [], "sentences": [
                    {"id": f"r{i + 1}", "text": f"Plain {label} {i + 1}.", "covers": [f"s{number}.{i + 1}"]}
                    for i in range(count)]}
                if with_role:
                    entry.update(role_in_paragraph="It opens the argument.", notes=[])
                chunks.append(entry)
            return {"chunks": chunks}
        return None

    live_server.client.responders.insert(0, respond)
    try:
        render_unit(live_server, doc["reading_unit_id"])
    finally:
        live_server.client.responders.remove(respond)
    return doc["reading_unit_id"]


def answer(req):
    if req.meta.get("kind") != "context_section":
        return None
    return {"text": "Here the section turns from counting to use."}


@pytest.fixture
def reading(page, live_server):
    set_settings(live_server, **DEFAULTS)
    live_server.client.responders.insert(0, answer)
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    page.wait_for_selector("body[data-ready='1']")
    yield page
    live_server.client.responders.remove(answer)
    set_settings(live_server, **DEFAULTS)
    assert page.errors == []


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".focus-grid .cell.source .sentence.active")


def calls(live_server) -> int:
    return sum(1 for r in live_server.client.requests if r.meta.get("kind") == "context_section")


def level(page, name):
    return page.locator(f".context-level[data-level='{name}']")


def test_collapsed_by_default_and_the_paragraph_level_needs_no_request(reading, live_server):
    open_unit(reading, seed(live_server))
    assert reading.locator(".context-level").count() == 3
    assert reading.locator(".context-body").count() == 0
    requests = []
    reading.on("request", lambda r: requests.append(r.url) if "/context" in r.url else None)
    reading.keyboard.press("z")
    body = level(reading, "paragraph").locator(".context-body")
    body.wait_for()
    text = body.text_content()
    assert "It opens the argument." in text and "Interpretation · AI-generated" in text
    assert "About s1.1: “The" in text
    assert requests == []
    reading.keyboard.press("Shift+Z")
    wait_until(reading, "!document.querySelector('.context-body')")


def test_an_older_rendering_offers_to_regenerate_for_the_paragraph_level(reading, live_server):
    open_unit(reading, seed(live_server, with_role=False))
    reading.keyboard.press("z")
    body = level(reading, "paragraph").locator(".context-body")
    assert body.locator("button.context-regenerate").text_content() == "Regenerate to add"


def test_section_asks_with_a_price_then_loads_and_returns_instantly(reading, live_server):
    open_unit(reading, seed(live_server))
    before = calls(live_server)
    level(reading, "section").get_by_role("button", name="In this section").click()
    button = level(reading, "section").locator("button.context-load")
    button.wait_for()
    assert "Load (≈$" in button.text_content()
    reading.wait_for_timeout(1200)
    assert calls(live_server) == before  # open, but no limit: never without a click
    button.click()
    text = level(reading, "section").locator(".context-text")
    text.wait_for()
    body = level(reading, "section").text_content()
    assert "turns from counting" in body and "Interpretation · AI-generated" in body and "About s1.1" in body
    reading.keyboard.press("j")
    level(reading, "section").locator("button.context-load").wait_for()
    reading.keyboard.press("k")
    text.wait_for()
    assert calls(live_server) == before + 1
    reading.reload()
    reading.wait_for_selector(".context-text")  # open levels are kept, and the layer is stored
    assert calls(live_server) == before + 1


def test_with_a_limit_it_loads_after_the_focus_rests(reading, live_server):
    unit = seed(live_server)
    set_settings(live_server, context__auto_limit_usd=1, focus__open_levels=["section"])
    reading.reload()
    reading.wait_for_selector("body[data-ready='1']")
    before = calls(live_server)
    open_unit(reading, unit)
    reading.wait_for_timeout(300)
    assert calls(live_server) == before
    reading.wait_for_selector(".context-text")
    assert calls(live_server) == before + 1


def test_prefetch_loads_at_most_the_next_two_runs(reading, live_server):
    unit = seed(live_server)
    set_settings(live_server, context__auto_limit_usd=1, context__prefetch=True)
    reading.reload()
    reading.wait_for_selector("body[data-ready='1']")
    before = calls(live_server)
    open_unit(reading, unit)
    for _ in range(60):
        if calls(live_server) >= before + 2:
            break
        reading.wait_for_timeout(100)
    reading.wait_for_timeout(1000)
    assert calls(live_server) == before + 2


def test_prefetch_is_off_by_default_and_confirmed_when_enabled(reading, live_server):
    reading.goto(reading.url.split("#")[0] + "#/settings")
    box = reading.locator("#context-prefetch")
    box.wait_for()
    assert not box.is_checked()
    box.click()
    assert not box.is_checked()  # no limit yet
    reading.locator("#context-limit").fill("0.05")
    reading.locator("#context-limit").blur()
    box.click()
    dialog = reading.locator("#prefetch-dialog")
    dialog.wait_for()
    assert "$" in dialog.text_content() and "per sentence" in dialog.text_content()
    dialog.get_by_role("button", name="Cancel").click()
    assert not box.is_checked()
    box.click()
    reading.locator("#prefetch-dialog").get_by_role("button", name="Turn on prefetch").click()
    with live_server.http() as h:
        for _ in range(50):
            if h.get("/api/settings").json()["context.prefetch"]:
                break
            reading.wait_for_timeout(50)
        assert h.get("/api/settings").json()["context.prefetch"] is True


def book_answer(req):
    if req.meta.get("kind") == "context_book":
        return {"text": "Later chapters come back to this as the account of tools."}
    if req.meta.get("kind") == "preread_contents":
        return {"text": "Two parts, on rooms and on tools."}
    return None


def test_the_book_level_of_a_single_unit_says_there_is_no_wider_book(reading, live_server):
    open_unit(reading, seed(live_server))
    level(reading, "book").get_by_role("button", name="In the book").click()
    text = level(reading, "book").locator(".context-missing")
    text.wait_for()
    assert "single unit" in text.text_content()
    assert level(reading, "book").locator("button").count() == 1  # only the toggle


def test_the_book_level_offers_the_contents_then_explains(reading, live_server):
    unit_id = seed(live_server)
    state = live_server.state
    unit = units_repo.get_unit(state.db, unit_id)
    units_repo.insert_unit(state.db, document_id=unit["document_id"], boundary_set_id=unit["boundary_set_id"],
                           seq=1, title="Tools", text_sha256="x")
    live_server.client.responders.insert(0, book_answer)
    try:
        open_unit(reading, unit_id)
        level(reading, "book").get_by_role("button", name="In the book").click()
        missing = level(reading, "book").locator(".context-missing")
        missing.wait_for()
        assert "1 of 2 units" in missing.text_content()
        level(reading, "book").locator("button.context-survey").click()
        dialog = reading.locator("#estimate-dialog")
        dialog.wait_for()
        assert "$" in dialog.text_content()
        dialog.get_by_role("button", name="Pre-read the contents").click()
        button = level(reading, "book").locator("button.context-load")
        button.wait_for()
        assert "Load (≈$" in button.text_content()
        button.click()
        level(reading, "book").locator(".context-text").wait_for()
        text = level(reading, "book").text_content()
        assert "account of tools" in text and "Interpretation · AI-generated" in text
        assert f"Draws on: {unit['title']}" in text
    finally:
        live_server.client.responders.remove(book_answer)
