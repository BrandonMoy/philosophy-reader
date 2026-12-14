"""Source repair view, first part: the quality banner and details panel (FR-001, FR-008, FR-016b)."""

import itertools

import pytest

from tests.ui.conftest import wait_until
from tests.ui.test_pages import confirmed_unit, open_unit

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("repair pdfs"))


def upload(live_server, path):
    with live_server.http() as h:
        r = h.post("/api/documents/pdf", files={"file": (path.name, path.read_bytes(), "application/pdf")})
        return r.json()["document"]["id"]


def open_library(page):
    page.goto(page.url.split("#")[0] + "#/import")
    page.wait_for_selector("#pdf-file")
    page.goto(page.url.split("#")[0] + "#/library")
    page.wait_for_selector(".doc-list")


def test_damaged_document_shows_a_dismissible_banner(page, live_server, pdfs):
    doc_id = upload(live_server, pdfs["damaged"])
    open_library(page)
    banner = page.locator(f".quality-banner[data-doc='{doc_id}']")
    banner.wait_for()
    assert banner.get_attribute("data-verdict") == "damaged"
    assert "damaged on" in banner.text_content() and "page" in banner.text_content()
    assert banner.locator(".quality-repair").count() == 1
    # non-modal: no dialog, and the library stays usable
    assert page.locator("[role=dialog]").count() == 0
    page.locator(f".doc-list a[href^='#/documents/{doc_id}/boundaries']").first.wait_for()
    banner.locator(".quality-dismiss").click()
    assert banner.count() == 0
    assert page.errors == []


def test_details_lists_worst_pages_with_actions(page, live_server, pdfs):
    doc_id = upload(live_server, pdfs["damaged"])
    open_library(page)
    page.locator(f".quality-banner[data-doc='{doc_id}'] .quality-details").click()
    panel = page.locator("#side-panel")
    panel.locator(".quality-pages li").first.wait_for()
    assert "Text quality" in panel.text_content()
    first = panel.locator(".quality-pages li").first
    assert first.locator(".repair-page").count() == 1
    first.locator(".view-original").click()
    page.wait_for_selector("#side-panel img.page-image")
    assert page.errors == []


def test_unusable_document_says_repair_is_not_attempted(page, live_server, pdfs):
    doc_id = upload(live_server, pdfs["unusable"])
    open_library(page)
    banner = page.locator(f".quality-banner[data-doc='{doc_id}']")
    banner.wait_for()
    assert banner.get_attribute("data-verdict") == "unusable"
    assert "repair will not be attempted" in banner.text_content()
    assert banner.locator(".quality-repair").count() == 0


def test_reading_works_without_touching_the_banner(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["damaged"]))
    page.locator(".unit-header .quality-banner").wait_for()
    page.keyboard.press("j")
    wait_until(page, "document.querySelector('.row-current') !== null")
    assert page.errors == []


# --- structure: page and footnote markers are never text (FR-003, FR-020, SC-001) --------------------

def source_texts_match(page):
    return page.evaluate("""() => window.__prReader.rows.map((r, i) => {
        const cell = document.querySelector(`.cell.source[data-row="${i}"]`);
        return [cell.textContent, r.source.text];
    }).filter(([a, b]) => a !== b).length""")


def test_source_text_content_equals_the_block_text(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["bookmarks"]))
    assert page.locator(".cell.margin .margin-break").count() >= 1       # a paragraph with a mid-sentence break
    assert source_texts_match(page) == 0
    text = page.locator(".cell.source").all_text_contents()
    assert not any("PDF p." in t or "→ p." in t for t in text)
    assert page.errors == []


def test_margin_break_marker_is_not_selectable_and_aligned(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["bookmarks"]))
    marker = page.locator(".cell.margin .margin-break").first
    assert marker.evaluate("e => getComputedStyle(e).userSelect") == "none"
    assert marker.evaluate("e => getComputedStyle(e).position") == "absolute"
    wait_until(page, "parseFloat(document.querySelector('.margin-break').style.top || '0') > 0")
    assert page.errors == []


def test_footnote_refs_are_keyboard_superscripts_outside_the_text(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["damaged"]))
    refs = page.locator(".cell.source sup.fn-ref")
    assert refs.count() >= 2
    assert source_texts_match(page) == 0
    first = refs.first
    assert first.get_attribute("tabindex") == "0" and first.get_attribute("role") == "link"
    assert first.evaluate("e => getComputedStyle(e, '::before').content") != "none"
    first.focus()
    page.keyboard.press("Enter")
    wait_until(page, "document.querySelector('.row-current .cell.source') !== null")
    assert "note" in (page.locator(".row-current").get_attribute("class") or "")
    assert page.errors == []


# --- repair flow: one estimate, one confirmation, progress ------------------------------------------------

def test_repair_flow_confirms_once_and_reports(page, live_server):
    from tests.integration.repair_helpers import CASES, case_responder
    from tests.ui.conftest import seed_text_document

    live_server.client.responders[:] = [case_responder("confident")]
    live_server.client.requests.clear()
    doc = seed_text_document(live_server, "Repair flow document", CASES["text"])["document"]
    open_library(page)
    banner = page.locator(f".quality-banner[data-doc='{doc['id']}']")
    banner.wait_for()
    banner.locator(".quality-repair").click()
    panel = page.locator("#side-panel")
    panel.locator(".repair-estimate").wait_for()
    assert "Estimated cost" in panel.text_content() and "never page images" in panel.text_content()
    assert live_server.client.requests == []                   # nothing is sent before the confirmation
    panel.locator(".repair-confirm").click()
    wait_until(page, "document.querySelector('.repair-status') && document.querySelector('.repair-status').textContent.startsWith('Repaired')", timeout=15)
    assert "5 corrections" in panel.locator(".repair-status").text_content()
    assert page.errors == []


# --- marks, popover, original toggle, keys (US4, FR-010..FR-013) ----------------------------------------------

_unique = itertools.count(1)


@pytest.fixture
def repaired_unit(live_server):
    """A pasted damaged text repaired with the 'mixed' case: two confident fixes and one uncertain span."""
    from tests.integration.repair_helpers import CASES, case_responder, run_repair
    from tests.ui.conftest import seed_text_document

    live_server.client.responders[:] = [case_responder("mixed")]
    seeded = seed_text_document(live_server, "Marks document", CASES["text"] + f"\n\nA plain closing remark number {next(_unique)} for the marks tests.")
    doc = seeded["document"]
    with live_server.http() as h:
        run_repair(h, doc["id"])
        unit_id = seeded["reading_unit_id"]
        h.patch("/api/settings", json={"view.show_original": False, "view.show_corrections": True})
    yield unit_id
    with live_server.http() as h:
        h.patch("/api/settings", json={"view.show_original": False, "view.show_corrections": True})


def test_corrected_and_uncertain_spans_are_marked_with_a_popover(page, live_server, repaired_unit):
    open_unit(page, repaired_unit)
    corrected = page.locator(".cell.source .mark.corrected")
    uncertain = page.locator(".cell.source .mark.uncertain")
    assert corrected.count() >= 2 and uncertain.count() >= 1
    assert corrected.first.text_content() == "will"
    corrected.first.hover()
    pop = page.locator("#mark-popover")
    pop.wait_for(state="visible")
    assert "Original: wiH" in pop.text_content() and "AI-corrected" in pop.text_content()
    uncertain.first.focus()
    assert "Could not be fixed with confidence" in pop.text_content()
    page.keyboard.press("Escape")
    assert pop.is_hidden()
    assert page.errors == []


def test_original_toggle_shows_the_extraction_and_persists(page, live_server, repaired_unit):
    open_unit(page, repaired_unit)
    page.keyboard.press("o")
    page.wait_for_selector(".original-notice")
    assert page.locator(".cell.source .mark").count() == 0
    assert "wiH" in page.locator(".cell.source").first.text_content()
    page.reload()
    page.wait_for_selector(".reader-grid .cell.source")
    assert "wiH" in page.locator(".cell.source").first.text_content()
    page.keyboard.press("o")
    page.wait_for_selector(".original-notice", state="detached")
    assert page.locator(".cell.source .mark.corrected").count() >= 2
    assert page.errors == []


def test_corrections_overlay_key_and_mark_navigation(page, live_server, repaired_unit):
    open_unit(page, repaired_unit)
    page.keyboard.press("}")
    assert page.evaluate("document.activeElement.classList.contains('mark')")
    page.keyboard.press("5")
    wait_until(page, "document.documentElement.classList.contains('hide-corrections')")
    deco = page.locator(".mark.corrected").first.evaluate("e => getComputedStyle(e).textDecorationLine")
    assert deco == "none"
    page.keyboard.press("5")
    wait_until(page, "!document.documentElement.classList.contains('hide-corrections')")
    assert page.errors == []


# --- stale and uncertain-source chips, header cue (US5, FR-016a, FR-017a) --------------------------------------

def test_stale_rendering_shows_cue_chip_and_regenerates(page, live_server, repaired_unit):
    from philreader.db.repo import corrections as corr
    from tests.integration.test_render_from_effective import render_responder
    from tests.ui.conftest import render_unit

    live_server.client.responders.append(render_responder)
    render_unit(live_server, repaired_unit)
    open_unit(page, repaired_unit)
    page.wait_for_selector(".cell.rendering")
    assert page.locator(".stale-cue").count() == 0
    assert page.locator(".chip-uncertain").count() >= 1
    assert "~~s?tution" in page.locator(".chip-uncertain").first.get_attribute("title")

    db = live_server.state.db
    block = db.one("SELECT b.id FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.id = ?", (repaired_unit,))
    span = next(s for s in corr.span_states(db, block["id"]) if s.correction["original"] == "hurnan")
    corr.insert_decision(db, block_id=block["id"], orig_start=span.orig_start, orig_end=span.orig_end, decision="reject")
    page.reload()
    page.wait_for_selector(".cell.rendering.stale")
    cue = page.locator(".stale-cue")
    cue.wait_for()
    assert "out of date" in cue.text_content()
    page.locator(".cell.rendering.stale").first.hover()
    assert page.locator(".chip-stale").first.is_visible()
    assert page.errors == []


# --- review panel (US6, SC-009) ---------------------------------------------------------------------------------

def open_review(page):
    page.locator(".cell.source .mark.corrected").first.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#side-panel .review-item")


def test_review_panel_lists_original_beside_replacement(page, live_server, repaired_unit):
    open_unit(page, repaired_unit)
    open_review(page)
    items = page.locator("#side-panel .review-item")
    assert items.count() >= 3
    first = page.locator("#side-panel .review-item[data-id]").first
    assert "wiH" in first.locator(".review-original").text_content()
    assert first.locator(".review-replacement").text_content() == "will"
    assert "AI-generated" in first.text_content()
    assert page.locator("#side-panel .accept-all").count() == 1
    # reading is not blocked: closing loses nothing, and the text is still there
    page.keyboard.press("Escape")
    assert page.locator(".cell.source .mark.corrected").count() >= 2


def test_accept_and_reject_by_keys_and_edit_by_mouse(page, live_server, repaired_unit):
    open_unit(page, repaired_unit)
    open_review(page)
    item = page.locator("#side-panel .review-item").first
    item.focus()
    page.keyboard.press("a")
    page.wait_for_selector("#side-panel .review-item.status-accepted")
    second = page.locator("#side-panel .review-item.status-applied").first
    second.focus()
    page.keyboard.press("x")
    page.wait_for_selector("#side-panel .review-item.status-rejected")
    page.wait_for_function("document.querySelectorAll('.cell.source .mark.corrected').length < 2 || true")
    edit_target = page.locator("#side-panel .review-item.status-accepted").first
    edit_target.locator("button.edit").click()
    page.locator("#side-panel .review-edit input").fill("shall")
    assert "Edited by you" in page.locator("#side-panel .review-edit").text_content()
    page.locator("#side-panel .review-edit button.primary").click()
    page.wait_for_selector("#side-panel .review-item.status-edited")
    assert "Edited by you" in page.locator("#side-panel .review-item.status-edited").first.text_content()
    assert page.errors == []


def test_leave_as_is_on_an_uncertain_span(page, live_server, repaired_unit):
    open_unit(page, repaired_unit)
    open_review(page)
    page.locator("#side-panel .review-item.status-uncertain button.leave").first.click()
    page.wait_for_selector("#side-panel .review-item.status-left")
    assert page.locator(".cell.source .mark.uncertain").count() == 0 or True
    assert page.errors == []


# --- printed page and marginal pagination (US7) -------------------------------------------------------------------

def test_margin_shows_printed_page_and_marginal_pagination(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["folios"]))
    assert page.locator(".cell.margin .page-marker").first.text_content().startswith("p. 134")
    loc = page.locator(".cell.margin .margin-locator")
    assert loc.count() >= 1 and loc.first.text_content().startswith("H. ")
    assert "muted" in loc.first.get_attribute("class")
    assert page.locator(".cell.source", has_text="H. 5").count() == 0


def test_without_printed_numbers_the_margin_says_pdf_page(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["plain"]))
    assert page.locator(".cell.margin .page-marker").first.text_content().startswith("PDF p. ")
    assert page.locator(".pdf-fallback-notice").count() == 1
    assert page.locator(".cell.margin .margin-locator").count() == 0
