"""Flags, glosses, reading marks, notes, check results, and the re-render offer (specs/003 contracts/ui-checks.md)."""

import pytest

from philreader.db.repo import calls as calls_repo
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.client import ModelRequest
from tests.integration.test_checks_api import ONE, TEXT
from tests.integration.test_quality_retry import GOOD, NEAR, SECOND, SECOND_GOOD, SOURCE, chunk
from tests.ui.conftest import render_unit, seed_text_document, wait_until

pytestmark = pytest.mark.ui

PARAGRAPHS = TEXT.split("\n\n")[0] + "\n\n" + SOURCE
OFFER_TEXT = "The offer chapter.\n\n" + SECOND


def note(rendered, source, **extra):
    return {"rendered_sentence": "r1", "rendered": rendered, "source_sentence": "s1.1", "source": source, **extra}


def one():
    term = {"entry": "g1", "rendered_sentence": "r1", "rendered": "facticity", "source_sentence": "s1.1",
            "source": "facticity"}
    return {"chunk": "c1.1", "sentences": [{"id": "r1", "text": ONE, "covers": ["s1.1"]}], "terms": [term],
            "glosses": [note("colo", "colo", gloss="Latin: I cultivate")],
            "readings": [note("will", "wiH", read_as="will")]}


def add_old_ambiguity(server, unit_id):
    """Renderings made before spec 004 carry ambiguity annotations; the reading view still shows them."""
    with server.http() as h:
        row = h.get(f"/api/units/{unit_id}").json()["rows"][0]
    sentence = row["shown_version"]["sentences"][0]
    start = sentence["text"].index("a field")
    quality_repo.insert_annotations(server.state.db, row["shown_version"]["id"], [
        {"kind": "ambiguity", "source_sentence_id": row["source"]["sentences"][0]["id"], "sentence_index": 0,
         "r_start": start, "r_end": start + len("a field"), "gloss": "this can mean land or a subject"}],
        [sentence["id"]])


@pytest.fixture(scope="module")
def unit(live_server):
    def responder(req):
        sent = str(req.messages)
        if "facticity of the matter" not in sent:
            return None
        if req.meta.get("kind") == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1", "p2"]}],
                    "glossary": [{"term": "facticity", "surface_forms": ["facticity"], "rendered_as": "facticity",
                                  "gloss": "the fact of already being somewhere", "kind": "term"}],
                    "blocks": [{"block": b, "role_note": "r", "background_topic": None} for b in ("p1", "p2")]}
        table = {"c1.1": one(), "c2.1": chunk("c2.1", NEAR)}
        return {"chunks": [table[x] for x in req.meta["chunks"]]}

    live_server.client.responders.append(responder)
    doc = seed_text_document(live_server, "Checks", PARAGRAPHS)
    render_unit(live_server, doc["reading_unit_id"])
    add_old_ambiguity(live_server, doc["reading_unit_id"])
    yield doc["reading_unit_id"]
    live_server.client.responders.remove(responder)


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .row-ready")


def margin(page, row):
    return page.locator(f'.cell.margin[data-row="{row}"]')


def visible(page, selector):
    return page.evaluate("s => [...document.querySelectorAll(s)].some(e => e.offsetParent !== null)", selector)


def test_flag_only_on_the_failing_row_with_its_wording_and_key_7(page, unit):
    open_unit(page, unit)
    flag = margin(page, 1).locator(".check-flag")
    assert flag.count() == 1 and flag.is_visible()          # without hover
    assert margin(page, 0).locator(".check-flag").count() == 0
    assert "Too close to source" in flag.get_attribute("aria-label")
    flag.focus()
    assert "Too close to source" in page.locator("#check-popover").text_content()
    page.keyboard.press("7")
    wait_until(page, "document.documentElement.classList.contains('hide-flags')")
    assert not flag.is_visible()
    page.keyboard.press("7")
    wait_until(page, "!document.documentElement.classList.contains('hide-flags')")


def test_glosses_are_drawn_without_changing_the_text_and_key_6_hides_them(page, unit):
    open_unit(page, unit)
    cell = page.locator('.cell.rendering[data-row="0"]')
    assert cell.locator(".rendering-text").text_content() == ONE      # nothing is added to the text
    glosses = cell.locator(".gloss")
    assert glosses.count() == 2
    assert glosses.nth(1).get_attribute("data-gloss") == "Latin: I cultivate"
    assert glosses.nth(1).get_attribute("aria-label") == "AI-generated gloss: Latin: I cultivate"
    assert glosses.nth(0).evaluate("e => getComputedStyle(e).userSelect") == "none"
    cell.locator(".ambiguity").focus()
    popover = page.locator("#check-popover")
    assert "AI-generated interpretation" in popover.text_content()
    assert "this can mean land or a subject" in popover.text_content()
    page.keyboard.press("6")
    wait_until(page, "document.documentElement.classList.contains('hide-glosses')")
    assert not visible(page, ".gloss") and not visible(page, ".ambiguity")
    page.keyboard.press("6")
    wait_until(page, "!document.documentElement.classList.contains('hide-glosses')")


def test_reading_mark_shows_the_source_word_and_follows_key_5(page, unit):
    open_unit(page, unit)
    mark = page.locator('.cell.rendering[data-row="0"] .reading-mark')
    assert mark.text_content() == "will"
    mark.focus()
    assert page.locator("#check-popover").text_content() == "Source has 'wiH'; read as 'will' · AI-inferred"
    line = lambda: mark.evaluate("e => getComputedStyle(e).textDecorationLine")
    assert line() == "underline"
    page.keyboard.press("5")
    wait_until(page, "document.documentElement.classList.contains('hide-corrections')")
    assert line() == "none"
    page.keyboard.press("5")
    wait_until(page, "!document.documentElement.classList.contains('hide-corrections')")


def test_check_results_open_only_on_request(page, unit):
    open_unit(page, unit)
    panel = page.locator("#side-panel")
    assert not panel.is_visible()
    page.keyboard.press("j")
    page.keyboard.press("i")
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    text = panel.text_content()
    for part in ("Check results", "Too close to source", "Overlap with the source", "Length", "Earlier attempts"):
        assert part in text, part
    page.keyboard.press("Escape")
    assert not panel.is_visible()
    margin(page, 0).hover()
    page.locator(".cell.source[data-row='0']").hover()
    margin(page, 0).locator(".row-menu button.check-results").click()
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    assert "No check failed" in panel.text_content()


def stored(live_server, title, text, renderings):
    """A unit with renderings that were stored before checks existed."""
    doc = seed_text_document(live_server, title, text)
    state = live_server.state
    earlier = ModelRequest(purpose="render", model_family="opus", model_resolved="m", prompt_id="render",
                           prompt_version="1", profile_id="philosophy", profile_version="1", params={}, system="",
                           messages=[])
    call_id = calls_repo.start_call(state.db, earlier, f"stored-{title}")
    calls_repo.finish_call(state.db, call_id, status="ok", response={})
    for c, rendering in zip(chunks_repo.chunks_for_unit(state.db, doc["reading_unit_id"]), renderings):
        sentence = state.db.one("SELECT id FROM source_sentences WHERE block_id = ?", (c["block_id"],))
        v = renderings_repo.insert_rendering_version(
            state.db, chunk_id=c["id"], author="ai", request={"kind": "initial"},
            sentences=[{"text": rendering, "covers": [sentence["id"]]}], preread_version_id=None,
            provenance_call_id=call_id)
        chunks_repo.mark_ready(state.db, c["id"], v["id"])
    return doc["reading_unit_id"]


def test_failing_rows_are_offered_and_rendered_after_confirmation(page, live_server):
    def responder(req):
        if req.meta.get("kind") == "render_feedback" and "offer chapter" in str(req.messages):
            return {"chunks": [chunk(label, SECOND_GOOD) for label in req.meta["chunks"]]}
        return None

    live_server.client.responders.append(responder)
    try:
        unit_id = stored(live_server, "Offer", OFFER_TEXT, ["A chapter on offer.", SECOND])
        open_unit(page, unit_id)
        cue = page.locator(".failed-cue")
        assert "1 paragraph failed checks" in cue.text_content()
        cue.locator("button.failed-rerender").click()
        page.wait_for_selector("#estimate-dialog")
        assert "$" in page.locator("#estimate-dialog").text_content()
        page.locator("#estimate-dialog button.primary").click()
        wait_until(page, "!document.querySelector('.failed-cue') && !document.querySelector('.check-flag')", 15)
        assert SECOND_GOOD in page.locator('.cell.rendering[data-row="1"]').text_content()
    finally:
        live_server.client.responders.remove(responder)


def test_the_offer_can_be_dismissed(page, live_server):
    unit_id = stored(live_server, "Dismissed", "The second offer.\n\n" + SOURCE, [GOOD, NEAR])
    open_unit(page, unit_id)
    page.locator(".failed-cue button.failed-dismiss").click()
    assert page.locator(".failed-cue").count() == 0
    page.keyboard.press("2")          # changes a setting and back again
    wait_until(page, "document.documentElement.classList.contains('hide-hover')")
    page.keyboard.press("2")
    wait_until(page, "!document.documentElement.classList.contains('hide-hover')")
    page.locator(".unit-toolbar button.toggle", has_text="Sentence view").click()      # redraws the toolbar
    wait_until(page, "document.querySelector('.sentence-row')")
    assert page.locator(".failed-cue").count() == 0
    page.locator(".unit-toolbar button.toggle", has_text="Sentence view").click()
    wait_until(page, "!document.querySelector('.sentence-row')")
    assert page.locator(".failed-cue").count() == 0
