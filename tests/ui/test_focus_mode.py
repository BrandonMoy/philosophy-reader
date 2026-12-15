"""Self-test mode (was "Focus mode"): read first, then check (001 US5, FR-026)."""

import pytest

from tests.fixtures.scenarios import load, scenario_text
from tests.ui.conftest import render_unit, seed_text_document, wait_until
from tests.ui.test_rows_alignment import row_tops

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def kant_unit(live_server):
    sc = load("us1_kant.json")["scenario"]
    doc = seed_text_document(live_server, sc["title"], scenario_text(sc))
    render_unit(live_server, doc["reading_unit_id"])
    return doc["reading_unit_id"]


@pytest.fixture(autouse=True)
def reset_settings(live_server):
    with live_server.http() as h:
        h.patch("/api/settings", json={"focus_mode": False, "self_check": False})
    yield
    with live_server.http() as h:
        h.patch("/api/settings", json={"focus_mode": False, "self_check": False})


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .row-ready")


def test_focus_hides_and_reveals_one_row(page, kant_unit):
    open_unit(page, kant_unit)
    page.keyboard.press("f")
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 5")
    assert page.locator(".cell.rendering .sentence").count() == 0
    assert page.locator(".row-note .role-note").count() == 0
    assert page.locator(".cell.source .sentence").count() > 0  # the source is always visible
    for src, ren, mar, *_ in row_tops(page):
        assert abs(src - ren) < 0.5
    page.keyboard.press("j")       # row 2
    page.keyboard.press("Space")
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 4")
    row2 = page.locator('.cell.rendering[data-row="1"]')
    assert row2.locator(".sentence").count() == 3
    assert page.locator('.row-note[data-row="1"] .role-note').count() == 1
    assert page.locator('.cell.rendering[data-row="0"] .reveal-placeholder').count() == 1
    page.locator('.cell.rendering[data-row="3"] .reveal-placeholder').click()   # by mouse
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 3")
    page.keyboard.press("f")
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 0")
    assert page.locator(".cell.rendering .sentence").count() > 10


def test_focus_persists_across_reload(page, kant_unit):
    open_unit(page, kant_unit)
    page.keyboard.press("f")
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 5")
    page.reload()
    page.wait_for_selector(".reveal-placeholder")
    assert page.locator(".reveal-placeholder").count() == 5


def test_self_check_flow(page, kant_unit, live_server):
    with live_server.http() as h:
        h.patch("/api/settings", json={"self_check": True, "focus_mode": True})
        before = h.get("/api/self-check/summary").json()["answered"]
    open_unit(page, kant_unit)
    page.reload()  # pick up the settings changed through the API
    page.wait_for_selector(".reveal-placeholder .self-check")
    overlays_before = page.evaluate("() => document.documentElement.className")
    page.keyboard.press("3")  # answers "no" instead of toggling the background-marker overlay
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 4")
    assert page.evaluate("() => document.documentElement.className") == overlays_before
    page.wait_for_selector('.cell.rendering[data-row="0"] .self-check')   # asked again after reveal
    page.keyboard.press("1")
    wait_until(page, "!document.querySelector('.cell.rendering[data-row=\"0\"] .self-check')")
    with live_server.http() as h:
        s = h.get("/api/self-check/summary").json()
    assert s["answered"] == before + 1
    # Space skips without recording.
    page.keyboard.press("j")
    page.keyboard.press("Space")
    wait_until(page, "document.querySelectorAll('.reveal-placeholder').length === 3")
    with live_server.http() as h:
        assert h.get("/api/self-check/summary").json()["answered"] == before + 1
