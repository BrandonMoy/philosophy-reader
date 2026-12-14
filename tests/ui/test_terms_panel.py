"""Term underlines and the glossary side panel (FR-016, FR-020, FR-028)."""

import pytest

from tests.fixtures.scenarios import load, scenario_text
from tests.ui.conftest import render_unit, seed_text_document, wait_until

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def terms_unit(live_server):
    sc = load("us2_kant_terms.json")["scenario"]
    doc = seed_text_document(live_server, sc["title"], scenario_text(sc))
    render_unit(live_server, doc["reading_unit_id"])
    return doc["reading_unit_id"]


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .row-ready")


def test_terms_have_dotted_underline_no_fill(page, terms_unit):
    open_unit(page, terms_unit)
    terms = page.locator(".cell.rendering .term")
    assert terms.count() == 10  # 4 in row 1, 6 in row 2
    style = terms.first.evaluate("""e => { const s = getComputedStyle(e);
        return [s.textDecorationStyle, s.backgroundColor]; }""")
    assert style[0] == "dotted"
    assert style[1] in ("rgba(0, 0, 0, 0)", "transparent")


def test_click_opens_panel_and_highlights_exact_source(page, terms_unit):
    open_unit(page, terms_unit)
    page.locator('.cell.rendering[data-row="1"] .term').nth(1).click()  # "empirical knowledge"
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    panel = page.locator("#side-panel")
    assert panel.locator("h2").text_content() == "empirical knowledge"
    assert "AI-suggested" in panel.text_content()
    assert "Knowledge whose source is experience." in panel.text_content()
    hl = page.locator('.cell.source[data-row="1"] .term-hl')
    assert hl.count() == 1
    assert hl.text_content() == "empirical knowledge"
    page.keyboard.press("Escape")
    assert not panel.is_visible()
    assert page.locator(".term-hl").count() == 0


def test_toggle_1_hides_underlines_panel_still_reachable(page, terms_unit):
    open_unit(page, terms_unit)
    page.keyboard.press("1")
    wait_until(page, "document.documentElement.classList.contains('hide-terms')")
    deco = page.locator(".cell.rendering .term").first.evaluate("e => getComputedStyle(e).textDecorationLine")
    assert deco == "none"
    page.keyboard.press("g")
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    page.keyboard.press("Escape")
    page.keyboard.press("1")
    wait_until(page, "!document.documentElement.classList.contains('hide-terms')")


def test_g_cycles_terms_of_current_row(page, terms_unit):
    open_unit(page, terms_unit)
    page.keyboard.press("j")  # row 2 is current
    page.keyboard.press("g")
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    title = page.locator("#side-panel h2")
    first = title.text_content()
    page.keyboard.press("g")
    wait_until(page, f"document.querySelector('#side-panel h2') && document.querySelector('#side-panel h2').textContent !== {first!r}")
    assert title.text_content() != first
    assert page.locator(".term-hl").count() == 1


def test_panel_edit_form_creates_user_version(page, terms_unit, live_server):
    open_unit(page, terms_unit)
    page.locator('.cell.rendering[data-row="0"] .term').first.click()
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    panel = page.locator("#side-panel")
    panel.locator("button.edit-entry").click()
    panel.locator("textarea[name=gloss]").fill("Independent of experience (edited).")
    panel.locator("button[type=submit]").click()
    wait_until(page, "document.querySelector('#side-panel').textContent.includes('Edited by you')")
    assert "Independent of experience (edited)." in panel.text_content()


def test_panel_sets_kind_and_words_that_must_not_replace_a_term(page, terms_unit, live_server):
    open_unit(page, terms_unit)
    page.locator('.cell.rendering[data-row="0"] .term').first.click()
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    panel = page.locator("#side-panel")
    title = panel.locator("h2").text_content()
    panel.locator("button.edit-entry").click()
    panel.locator("select[name=kind]").select_option("special_sense")
    panel.locator("input[name=confusable_with]").fill("earlier, innate")
    panel.locator("button[type=submit]").click()
    wait_until(page, "document.querySelector('#side-panel').textContent.includes('Must not be replaced by')")
    assert "Special sense" in panel.text_content()
    with live_server.http() as h:
        doc_id = h.get(f"/api/units/{terms_unit}").json()["unit"]["document_id"]
        entry = next(e for e in h.get(f"/api/documents/{doc_id}/glossary").json() if e["term"] == title)
    assert entry["kind"] == "special_sense" and entry["confusable_with"] == ["earlier", "innate"]
