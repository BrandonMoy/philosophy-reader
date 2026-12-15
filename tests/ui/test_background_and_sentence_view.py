"""Background notes in the side panel and the sentence view (US7, FR-012, FR-025)."""

import pytest

from tests.fixtures.scenarios import load, scenario_text
from tests.ui.conftest import render_unit, seed_text_document, wait_until

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def kant_unit(live_server):
    sc = load("us7_background.json")["scenario"]
    doc = seed_text_document(live_server, sc["title"], scenario_text(sc))
    render_unit(live_server, doc["reading_unit_id"])
    return doc["reading_unit_id"]


@pytest.fixture(autouse=True)
def paragraph_view(live_server):
    with live_server.http() as h:
        h.patch("/api/settings", json={"view_mode": "paragraph", "overlays": {"background": True}})
    yield
    with live_server.http() as h:
        h.patch("/api/settings", json={"view_mode": "paragraph", "overlays": {"background": True}})


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.reload()
    page.wait_for_selector(".reader-grid .row-ready")


def test_marker_only_on_flagged_rows_and_note_in_panel(page, kant_unit):
    open_unit(page, kant_unit)
    # A marker is built only while its paragraph is hovered or focused (specs/004 US4).
    markers = page.locator(".bg-marker")
    assert markers.count() == 0
    flagged = []
    for row in range(page.locator(".cell.source").count()):
        page.locator(f'.cell.source[data-row="{row}"]').hover()
        if markers.count():
            flagged.append(row)
    assert len(flagged) == 2 and 3 in flagged
    page.locator(f'.cell.source[data-row="{flagged[0]}"]').hover()
    markers.first.click()
    page.wait_for_selector("#side-panel:not([hidden]) .background-note")
    panel = page.locator("#side-panel")
    assert "AI-generated background" in panel.text_content()
    assert "Hume" in panel.locator(".background-note").text_content()
    # Never inline in the rendering column.
    assert page.locator(".cell.rendering .background-note").count() == 0
    page.keyboard.press("Escape")
    page.locator('.cell.source[data-row="0"]').click()
    page.keyboard.press("j")
    page.keyboard.press("j")
    page.keyboard.press("j")
    page.keyboard.press("b")
    page.wait_for_selector("#side-panel:not([hidden]) .background-note")


def test_toggle_3_hides_markers(page, kant_unit):
    open_unit(page, kant_unit)
    page.locator('.cell.source[data-row="3"]').hover()
    page.locator(".bg-marker").wait_for()
    page.keyboard.press("3")
    wait_until(page, "document.documentElement.classList.contains('hide-background')")
    assert not page.locator(".bg-marker").first.is_visible()
    page.keyboard.press("3")
    wait_until(page, "!document.documentElement.classList.contains('hide-background')")


def test_sentence_view_from_stored_alignment(page, kant_unit):
    open_unit(page, kant_unit)
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.keyboard.press("v")
    page.wait_for_selector(".sentence-row")
    # Row 2 (c2.1): s2.1 and s2.3 are covered by one rendered sentence (shown once, at s2.1, with a bracket).
    sub = page.locator('.sentence-row[data-chunk-row="1"]')
    assert sub.count() == 3
    assert sub.nth(0).locator(".cell.rendering .sentence").count() == 1
    assert sub.nth(0).locator(".multi-bracket").count() == 1
    assert sub.nth(1).locator(".cell.rendering .sentence").count() == 2  # s2.2 <- r2, r3
    assert sub.nth(2).locator(".cell.rendering .sentence").count() == 0  # s2.3: already shown at s2.1
    assert "(continued from s2.1)" in sub.nth(2).locator(".cell.rendering").text_content()
    assert not [u for u in requests if "/render" in u or "/regenerate" in u or "/background" in u]
    # Hover still works in sentence view.
    page.locator('.sentence-row[data-chunk-row="1"] .cell.source .sentence[data-label="s2.2"]').hover()
    assert page.locator('.sentence-row[data-chunk-row="1"] .cell.rendering .sentence.hl').count() == 2
    page.keyboard.press("v")
    wait_until(page, "document.querySelectorAll('.sentence-row').length === 0")


def test_J_K_step_through_sentences(page, kant_unit):
    open_unit(page, kant_unit)
    page.keyboard.press("j")  # row 2
    page.keyboard.press("J")
    wait_until(page, "document.querySelectorAll('.cell.rendering .sentence.hl').length === 1")
    first = page.locator(".cell.rendering .sentence.hl").get_attribute("data-rid")
    page.keyboard.press("J")
    wait_until(page, f"document.querySelector('.cell.rendering .sentence.hl') && "
                     f"document.querySelector('.cell.rendering .sentence.hl').dataset.rid !== {first!r}")
    page.keyboard.press("K")
    wait_until(page, f"document.querySelector('.cell.rendering .sentence.hl').dataset.rid === {first!r}")
