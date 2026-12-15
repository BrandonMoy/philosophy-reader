"""Row menu by mouse and keyboard (US4, FR-029, FR-033)."""

import pytest

from tests.fixtures.scenarios import load, scenario_text
from tests.ui.conftest import seed_text_document, wait_until

pytestmark = pytest.mark.ui


@pytest.fixture
def row_unit(live_server):
    sc = load("us4_kant_row.json")["scenario"]
    doc = seed_text_document(live_server, sc["title"], scenario_text(sc))
    unit_id = doc["reading_unit_id"]
    with live_server.http() as h:
        unit = h.get(f"/api/units/{unit_id}").json()
        if unit["rows"][0]["status"] != "ready":
            h.post(f"/api/units/{unit_id}/render", json={})
    return unit_id


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .row-ready")


def version_label(page):
    """The first row's version count, read with the row hovered; a single version has no arrows."""
    page.locator('.cell.source[data-row="0"]').hover()
    page.locator(".row-menu").first.wait_for()
    count = page.locator(".version-nav .count")
    return count.first.text_content() if count.count() else "1/1"


def test_regenerate_with_preset_by_keyboard(page, row_unit):
    open_unit(page, row_unit)
    before = version_label(page)
    page.keyboard.press("r")
    page.wait_for_selector("#regenerate-dialog")
    page.check("#regenerate-dialog input[value='simpler']")
    page.keyboard.press("Enter")
    for _ in range(100):  # the dialog took the pointer off the row, so it is hovered again for each look
        page.mouse.move(600, 10)
        if version_label(page) != before:
            break
        page.wait_for_timeout(100)
    assert version_label(page) != before
    assert "/" in version_label(page)


def test_version_arrows_and_keys(page, row_unit, live_server):
    with live_server.http() as h:
        cid = h.get(f"/api/units/{row_unit}").json()["rows"][0]["chunk_id"]
        if len(h.get(f"/api/chunks/{cid}/versions").json()) < 2:
            h.post(f"/api/chunks/{cid}/regenerate", json={"hint": "Use shorter sentences."})
    open_unit(page, row_unit)
    page.locator('.cell.source[data-row="0"]').hover()
    wait_until(page, "/\\/[2-9]/.test(document.querySelector('.version-nav .count')?.textContent)", 10)
    label = version_label(page)
    n, total = map(int, label.split("/"))
    page.keyboard.press("[")
    wait_until(page, f"document.querySelector('.version-nav .count').textContent === '{n - 1}/{total}'")
    page.keyboard.press("]")
    wait_until(page, f"document.querySelector('.version-nav .count').textContent === '{n}/{total}'")
    page.locator(".version-nav button.prev").click()
    wait_until(page, f"document.querySelector('.version-nav .count').textContent === '{n - 1}/{total}'")
    assert page.locator(".version-nav").first.text_content().startswith("‹")


def test_edit_sentence_shows_edited_badge(page, row_unit):
    open_unit(page, row_unit)
    page.keyboard.press("e")
    page.wait_for_selector("#edit-dialog textarea")
    page.locator("#edit-dialog textarea").first.fill("My own plain wording of the first claim.")
    page.click("#edit-dialog button[type=submit]")
    wait_until(page, "!!document.querySelector('.edited-badge')", 10)
    assert "My own plain wording" in page.locator('.cell.rendering[data-row="0"]').text_content()


def test_copy_includes_ai_note(page, row_unit):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    open_unit(page, row_unit)
    page.keyboard.press("c")
    wait_until(page, "window.__prLastCopy !== undefined", 5)
    text = page.evaluate("() => navigator.clipboard.readText()")
    assert "[AI-generated plain-English rendering — Philosophy Reader" in text


def test_sentence_regenerate_key(page, row_unit):
    open_unit(page, row_unit)
    before = version_label(page)
    page.keyboard.press("s")
    wait_until(page, f"(document.querySelector('.version-nav .count')?.textContent || '1/1') !== {before!r}"
                     " || !!document.querySelector('.status-chip.failed')", 10)


def test_failed_chip_with_reason_and_retry(page, row_unit):
    open_unit(page, row_unit)
    page.locator('.cell.source[data-row="0"]').hover()
    page.locator(".row-menu button.regenerate").first.click()
    page.wait_for_selector("#regenerate-dialog")
    page.check("#regenerate-dialog input[value='more_literal']")
    page.click("#regenerate-dialog button.primary")
    page.wait_for_selector(".status-chip.failed", timeout=10000)
    assert "declined" in page.locator(".failed-reason").first.text_content()
    assert page.locator("button.retry").count() == 1
    # The previous version is still shown next to the failure.
    assert page.locator('.cell.rendering[data-row="0"] .sentence').count() >= 1
