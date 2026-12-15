"""Keyboard operability (FR-033, SC-006) and WCAG AA contrast in both themes (FR-027, Principle XII)."""

import pytest

from tests.fixtures.scenarios import load, scenario_text
from tests.ui.conftest import render_unit, seed_text_document, set_settings, wait_until
from tests.ui.test_focus_notes import noted_unit, open_unit as open_focus, reading  # noqa: F401 - fixtures

pytestmark = pytest.mark.ui

R16 = ["j", "k", "J", "K", "Space", "f", "r", "s", "[", "]", "e", "c", "g", "b", "p", "v", "+", "-", "0",
       "1", "2", "3", "4", "Escape", "?",
       "6", "7", "i"]                      # specs/003: glosses, flags, check results


@pytest.fixture(scope="module")
def unit(live_server):
    sc = load("us2_kant_terms.json")["scenario"]
    doc = seed_text_document(live_server, sc["title"], scenario_text(sc))
    render_unit(live_server, doc["reading_unit_id"])
    return doc["reading_unit_id"]


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .row-ready")


def test_every_r16_key_is_bound(page, unit):
    open_unit(page, unit)
    keys = set(page.evaluate("() => window.__prKeys()"))
    assert set(R16) <= keys, set(R16) - keys
    page.keyboard.press("?")
    page.wait_for_selector("#keyboard-help")
    assert page.locator("#keyboard-help tr").count() >= len(R16)
    page.keyboard.press("Escape")
    assert page.locator("#keyboard-help").count() == 0


def test_navigation_font_size_and_escape_without_mouse(page, unit, live_server):
    open_unit(page, unit)
    page.keyboard.press("j")
    assert page.locator(".row-current").count() == 1
    assert page.locator('.row-current .cell.source[data-row="1"]').count() == 1
    page.keyboard.press("k")
    assert page.locator('.row-current .cell.source[data-row="0"]').count() == 1
    size = lambda: page.evaluate("() => getComputedStyle(document.querySelector('.reader-grid')).fontSize")
    base = size()
    page.keyboard.press("+")
    wait_until(page, f"getComputedStyle(document.querySelector('.reader-grid')).fontSize !== {base!r}")
    page.keyboard.press("0")
    wait_until(page, f"getComputedStyle(document.querySelector('.reader-grid')).fontSize === '18px'")
    page.keyboard.press("g")
    page.wait_for_selector("#side-panel:not([hidden])")
    page.keyboard.press("Escape")
    wait_until(page, "document.querySelector('#side-panel').hidden")


def test_tab_reaches_row_menu_and_side_panel(page, unit):
    open_unit(page, unit)
    reached_menu = False
    for _ in range(40):
        page.keyboard.press("Tab")
        if page.evaluate("() => !!document.activeElement.closest('.row-menu')"):
            reached_menu = True
            break
    assert reached_menu
    page.keyboard.press("g")
    page.wait_for_selector("#side-panel:not([hidden]) h2")
    page.locator("#side-panel").focus()
    page.keyboard.press("Tab")
    assert page.evaluate("() => !!document.activeElement.closest('#side-panel')")


def test_overlay_toggles_persist_across_reload(page, unit):
    open_unit(page, unit)
    for k in "1234":
        page.keyboard.press(k)
    wait_until(page, "['hide-terms','hide-hover','hide-background','hide-role-notes']"
                     ".every(c => document.documentElement.classList.contains(c))")
    page.reload()
    page.wait_for_selector(".reader-grid .row-ready")
    assert page.evaluate("() => ['hide-terms','hide-hover','hide-background','hide-role-notes']"
                         ".every(c => document.documentElement.classList.contains(c))")
    for k in "1234":
        page.keyboard.press(k)
    wait_until(page, "!['hide-terms','hide-hover','hide-background','hide-role-notes']"
                     ".some(c => document.documentElement.classList.contains(c))")


CONTRAST_JS = """(theme) => {
  document.documentElement.dataset.theme = theme;
  const css = getComputedStyle(document.documentElement);
  const v = (n) => css.getPropertyValue(n).trim();
  const lum = (hex) => {
    const c = hex.replace('#', '');
    const rgb = [0, 2, 4].map(i => parseInt(c.slice(i, i + 2), 16) / 255)
      .map(x => x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4));
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
  };
  const ratio = (a, b) => { const [x, y] = [lum(v(a)), lum(v(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const pairs = [['--text', '--bg'], ['--muted', '--bg'], ['--text', '--surface'], ['--muted', '--surface'],
                 ['--accent', '--bg'], ['--accent-text', '--accent'], ['--highlight-text', '--highlight'],
                 ['--danger', '--bg'], ['--streaming', '--bg'], ['--text', '--background-note-bg'],
                 ['--uncertain-line', '--bg'], ['--muted', '--current']];       // the check flag and glosses
  return pairs.map(([f, b]) => [f, b, ratio(f, b)]);
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_contrast_at_least_aa(page, unit, theme):
    open_unit(page, unit)
    for fg, bg, ratio in page.evaluate(CONTRAST_JS, theme):
        assert ratio >= 4.5, f"{theme}: {fg} on {bg} is {ratio:.2f}:1"
    # Rendered text really uses the tokens.
    color = page.evaluate("() => getComputedStyle(document.querySelector('.cell.source')).color")
    assert color.startswith("rgb")


# ---------- focus view (specs/004) ----------

# Colors as painted: every background from the root down is composited on a canvas, then the text color over it.
PAINTED_JS = """(selectors) => {
  const ctx = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const paint = (color) => { ctx.fillStyle = color; ctx.fillRect(0, 0, 1, 1); };
  const read = () => [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
  const lum = (rgb) => {
    const [r, g, b] = rgb.map(v => v / 255).map(x => x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  return selectors.map((selector) => {
    const node = document.querySelector(selector);
    if (!node) return [selector, 0];
    const chain = [];
    for (let e = node; e; e = e.parentElement) chain.unshift(getComputedStyle(e).backgroundColor);
    paint('#ffffff');
    chain.forEach(paint);
    const bg = read();
    paint(getComputedStyle(node).color);
    const [x, y] = [lum(read()), lum(bg)].sort((p, q) => q - p);
    return [selector, (x + 0.05) / (y + 0.05)];
  });
}"""

FOCUSED = [".sentence.active", ".focus-rendering .rendering-text", ".focus-rendering .panel-label",
           ".focus-notes .panel-label", ".note-kind", ".note-text", ".note-disputed", "button.context-toggle",
           ".context-body .panel-label", ".context-anchor", "p.context-text"]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_focused_text_and_interpretation_are_at_least_aa(reading, live_server, noted_unit, theme):
    set_settings(live_server, focus__open_levels=["paragraph"])
    reading.reload()
    reading.wait_for_selector("body[data-ready='1']")
    open_focus(reading, noted_unit)
    reading.wait_for_selector("p.context-text")
    reading.evaluate("t => { document.documentElement.dataset.theme = t; }", theme)
    reading.wait_for_timeout(100)  # colors are read after the theme change has been painted
    selectors = [s for s in FOCUSED if s != ".note-disputed"]
    for selector, ratio in reading.evaluate(PAINTED_JS, selectors):
        assert ratio >= 4.5, f"{theme}: {selector} is {ratio:.2f}:1"
    reading.locator(".note[data-kind='etymology'] .note-disputed").wait_for()
    for selector, ratio in reading.evaluate(PAINTED_JS, [".note-disputed"]):
        assert ratio >= 4.5, f"{theme}: {selector} is {ratio:.2f}:1"
    set_settings(live_server, focus__open_levels=[])


def test_focus_panel_is_reachable_and_usable_by_tab(reading, live_server, noted_unit):
    set_settings(live_server, focus__open_levels=[])
    reading.reload()
    reading.wait_for_selector("body[data-ready='1']")
    open_focus(reading, noted_unit)
    seen = set()
    for _ in range(80):
        reading.keyboard.press("Tab")
        kind = reading.evaluate("""() => {
            const e = document.activeElement;
            return e.classList.contains('note') ? 'note' : e.classList.contains('context-toggle') ? 'context' : '';
        }""")
        seen.add(kind)
        if kind == "context":
            break
    assert {"note", "context"} <= seen
    reading.keyboard.press("Enter")
    reading.wait_for_selector(".context-body")
    set_settings(live_server, focus__open_levels=[])
