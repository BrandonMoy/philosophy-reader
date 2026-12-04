"""Hover highlighting of counterparts (FR-015, SC-002)."""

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


def highlighted(page, side):
    return page.evaluate(f"""() => [...document.querySelectorAll('.cell.{side} .sentence.hl')]
        .map(e => e.dataset.label || e.dataset.rid)""")


def test_hover_rendered_highlights_covered_sources(page, kant_unit):
    open_unit(page, kant_unit)
    # Row 2 (c2.1): the first rendered sentence covers s2.1 and s2.3.
    page.locator('.cell.rendering[data-row="1"] .sentence').nth(0).hover()
    assert sorted(highlighted(page, "source")) == ["s2.1", "s2.3"]
    page.mouse.move(0, 0)
    assert highlighted(page, "source") == []


def test_hover_source_highlights_every_covering_sentence(page, kant_unit):
    open_unit(page, kant_unit)
    page.locator('.cell.source .sentence[data-label="s2.2"]').hover()
    rendered = page.locator('.cell.rendering[data-row="1"] .sentence.hl')
    assert rendered.count() == 2  # r2 and r3 both cover s2.2


def test_highlight_latency_under_100ms(page, kant_unit):
    open_unit(page, kant_unit)
    worst = page.evaluate("""async () => {
        const els = [...document.querySelectorAll('.cell .sentence')];
        let worst = 0;
        for (const el of els) {
            const t0 = performance.now();
            el.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
            await new Promise(r => requestAnimationFrame(() => r()));
            worst = Math.max(worst, performance.now() - t0);
            el.dispatchEvent(new MouseEvent('mouseout', {bubbles: true}));
        }
        return worst;
    }""")
    assert worst < 100


def test_hover_toggle_disables_highlight(page, kant_unit):
    open_unit(page, kant_unit)
    page.keyboard.press("2")
    wait_until(page, "document.documentElement.classList.contains('hide-hover')")
    page.locator('.cell.source .sentence[data-label="s2.2"]').hover()
    color = page.locator('.cell.rendering[data-row="1"] .sentence').nth(1).evaluate(
        "e => getComputedStyle(e).backgroundColor")
    assert color in ("rgba(0, 0, 0, 0)", "transparent")
    page.keyboard.press("2")
    wait_until(page, "!document.documentElement.classList.contains('hide-hover')")


def test_streaming_text_has_no_hover_links(page, live_server):
    """Partial text is shown in the 'not yet checked' style and is not hoverable."""
    doc = seed_text_document(live_server, "Unrendered", "First claim here.\n\nSecond claim there. It goes on.")
    unit_id = doc["reading_unit_id"]
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .cell.source")
    page.evaluate("""() => window.__prReader.applyEvent({type: 'chunk_partial',
        chunk_id: window.__prReader.rows[1].chunk_id, sentences: ['Partial words']})""")
    partial = page.locator('.cell.rendering[data-row="1"] .streaming-text')
    assert partial.count() == 1
    assert partial.locator(".sentence").count() == 0
