"""Paired, top-aligned rows (FR-021, SC-001) and AI labels (FR-013)."""

import pytest

from tests.fixtures.scenarios import load, scenario_text
from tests.ui.conftest import render_unit, seed_text_document, wait_until

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def kant_unit(live_server):
    sc = load("us1_kant.json")["scenario"]
    doc = seed_text_document(live_server, sc["title"], scenario_text(sc))
    render_unit(live_server, doc["reading_unit_id"])
    return doc["reading_unit_id"]


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .row-ready")


def row_tops(page):
    return page.evaluate("""() => [...document.querySelectorAll('.reader-grid [data-row]')]
        .filter(el => el.classList.contains('source'))
        .map(src => {
            const row = src.dataset.row;
            const ren = document.querySelector(`.cell.rendering[data-row="${row}"]`);
            const mar = document.querySelector(`.cell.margin[data-row="${row}"]`);
            return [src.getBoundingClientRect().top, ren.getBoundingClientRect().top,
                    mar.getBoundingClientRect().top, src.getBoundingClientRect().bottom,
                    ren.getBoundingClientRect().bottom];
        })""")


def test_rows_top_aligned_while_scrolling(page, kant_unit):
    page.set_viewport_size({"width": 1400, "height": 500})
    open_unit(page, kant_unit)
    for scroll in (0, 300, 900, 100000):
        page.evaluate(f"window.scrollTo(0, {scroll})")
        tops = row_tops(page)
        assert len(tops) == 5
        prev_bottom = None
        for src_top, ren_top, mar_top, src_bottom, ren_bottom in tops:
            assert abs(src_top - ren_top) < 0.5
            assert abs(src_top - mar_top) < 0.5
            if prev_bottom is not None:
                assert src_top >= prev_bottom - 0.5  # next row starts after both cells end
            prev_bottom = max(src_bottom, ren_bottom)


def test_single_scroll_container(page, kant_unit):
    open_unit(page, kant_unit)
    scrollers = page.evaluate("""() => [...document.querySelectorAll('#view *')].filter(el => {
        const s = getComputedStyle(el);
        return (s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight;
    }).length""")
    assert scrollers == 0


def test_header_label_and_role_notes(page, kant_unit):
    open_unit(page, kant_unit)
    assert page.locator(".grid-head.rendering").text_content().strip() == "Plain-English rendering — AI-generated"
    notes = page.locator(".row-note .role-note")
    assert notes.count() == 4  # once per paragraph: the split paragraph's second part has none
    assert notes.first.inner_text() == "Section heading"
    # The split paragraph's second row shows the continued cue.
    assert page.locator(".continues").count() >= 1


def test_role_note_toggle_persists(page, kant_unit, live_server):
    open_unit(page, kant_unit)
    assert page.locator(".role-note").first.is_visible()
    page.keyboard.press("4")
    wait_until(page, "document.documentElement.classList.contains('hide-role-notes')")
    assert not page.locator(".role-note").first.is_visible()
    page.reload()
    page.wait_for_selector(".reader-grid .row-ready")
    assert not page.locator(".role-note").first.is_visible()
    page.keyboard.press("4")
    wait_until(page, "!document.documentElement.classList.contains('hide-role-notes')")
