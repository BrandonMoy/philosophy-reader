"""The focus view from the keyboard (specs/004 US6, research R13)."""

import pytest

from tests.ui.conftest import set_settings, wait_until
from tests.ui.test_focus_notes import noted_unit, open_unit, reading  # noqa: F401 - fixtures

pytestmark = pytest.mark.ui

OPEN = ("[...document.querySelectorAll('.context-toggle[aria-expanded=true]')]"
        ".map((b) => b.closest('.context-level').dataset.level).join()")


def settings(live_server):
    with live_server.http() as h:
        return h.get("/api/settings").json()


def stored(reading, live_server, key, expected):
    for _ in range(50):
        if settings(live_server)[key] == expected:
            return
        reading.wait_for_timeout(50)
    assert settings(live_server)[key] == expected


@pytest.fixture(autouse=True)
def closed_levels(live_server):
    set_settings(live_server, focus__open_levels=[])
    yield
    set_settings(live_server, focus__open_levels=[], overlays={"notes": True})


def test_n_shows_and_hides_notes_and_it_persists(reading, live_server, noted_unit):
    open_unit(reading, noted_unit)
    reading.keyboard.press("n")
    reading.locator(".focus-notes").wait_for(state="hidden")
    for _ in range(50):
        if settings(live_server)["overlays"]["notes"] is False:
            break
        reading.wait_for_timeout(50)
    reading.reload()
    reading.wait_for_selector("body[data-ready='1']")
    reading.wait_for_selector(".sentence.active")
    assert not reading.locator(".focus-notes").is_visible()
    reading.keyboard.press("n")
    reading.locator(".focus-notes").wait_for(state="visible")


def test_z_opens_the_levels_in_order_and_shift_z_closes_the_widest(reading, live_server, noted_unit):
    open_unit(reading, noted_unit)
    for expected in ("paragraph", "paragraph,section", "paragraph,section,book", "paragraph,section,book"):
        reading.keyboard.press("z")
        wait_until(reading, f"{OPEN} === '{expected}'")
    stored(reading, live_server, "focus.open_levels", ["paragraph", "section", "book"])
    for expected in ("paragraph,section", "paragraph", ""):
        reading.keyboard.press("Shift+Z")
        wait_until(reading, f"{OPEN} === '{expected}'")


def test_escape_closes_a_dialog_or_panel_first_and_then_releases_focus(reading, noted_unit):
    open_unit(reading, noted_unit)
    reading.keyboard.press("?")
    reading.locator("#keyboard-help").wait_for()
    reading.keyboard.press("Escape")
    reading.locator("#keyboard-help").wait_for(state="detached")
    assert reading.locator(".sentence.active").count() == 1
    reading.keyboard.press("i")
    reading.locator("#side-panel").wait_for(state="visible")
    reading.keyboard.press("Escape")
    reading.locator("#side-panel").wait_for(state="hidden")
    assert reading.locator(".sentence.active").count() == 1
    reading.keyboard.press("Escape")
    reading.locator("#focus-panel").wait_for(state="hidden")
    assert reading.locator(".sentence.active").count() == 0
    reading.keyboard.press("j")
    reading.locator("#focus-panel").wait_for(state="visible")


def test_the_help_dialog_lists_every_key(reading, noted_unit):
    open_unit(reading, noted_unit)
    reading.keyboard.press("?")
    keys = reading.locator("#keyboard-help kbd").all_text_contents()
    for key in ("j", "↓", "k", "↑", "w", "d", "n", "z", "Z", "⌫", "Esc"):
        assert key in keys, key
    reading.keyboard.press("Escape")
