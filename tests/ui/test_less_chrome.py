"""A quiet page: controls on hover or focus only, one move line, a readable measure (specs/004 US4)."""

import pytest

from tests.ui.conftest import render_unit, seed_text_document, set_settings, wait_until

pytestmark = pytest.mark.ui

LONG = " ".join(f"Sentence number {i} of this long paragraph says that a thing is known by what one does with it, "
                "and not by staring at it from a distance." for i in range(1, 14))
TEXT = (f"A short first paragraph sets the question before us without yet answering it.\n\n{LONG}\n\n"
        "A closing paragraph returns to the question and leaves it open for the next chapter to take up.")
CONTROLS = ".row-menu, .view-page, .bg-marker, .version-nav"


@pytest.fixture(scope="module")
def unit(live_server):
    doc = seed_text_document(live_server, "Quiet", TEXT)
    sources = {}

    with live_server.http() as h:
        rows = h.get(f"/api/units/{doc['reading_unit_id']}").json()["rows"]
    parts = {}
    for row in rows:  # chunk labels are c<paragraph>.<part>, in reading order
        number = row["source"]["sentences"][0]["label"][1:].split(".")[0]
        parts[number] = parts.get(number, 0) + 1
        sources[f"c{number}.{parts[number]}"] = row["source"]["sentences"]

    def respond(req):
        if req.meta.get("kind") == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1", "p2", "p3"]}], "glossary": [],
                    "blocks": [{"block": f"p{i}", "role_note": f"Move {i}.", "background_topic": "A topic"
                                if i == 1 else None} for i in (1, 2, 3)]}
        if req.meta.get("kind") in ("render", "render_feedback"):
            return {"chunks": [chunk(label) for label in req.meta["chunks"]]}
        return None

    def chunk(label):
        covers = [s["label"] for s in sources[label]]
        return {"chunk": label, "terms": [], "notes": [], "role_in_paragraph": "",
                "sentences": [{"id": f"r{i + 1}", "text": f"Plain words for {c}.", "covers": [c]}
                              for i, c in enumerate(covers)]}

    live_server.client.responders.insert(0, respond)
    try:
        render_unit(live_server, doc["reading_unit_id"])
    finally:
        live_server.client.responders.remove(respond)
    return doc["reading_unit_id"]


@pytest.fixture(params=["side_by_side", "focus"])
def layout(request):
    return request.param


@pytest.fixture
def view(page, live_server, unit, layout):
    set_settings(live_server, reader_layout=layout, last_position=None, view_mode="paragraph", focus_mode=False)
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    page.wait_for_selector("body[data-ready='1']")
    page.goto(page.url.split("#")[0] + f"#/units/{unit}")
    page.wait_for_selector(".reader-grid .row-ready")
    wait_until(page, "document.fonts.status === 'loaded'")
    page.mouse.move(600, 10)
    yield page
    set_settings(live_server, reader_layout="side_by_side", last_position=None)
    assert page.errors == []


def cell(page, row):
    return page.locator(f".cell.source[data-row='{row}']")


def controls_of(page):
    """Row index of every control now in the page."""
    return page.evaluate("s => [...new Set([...document.querySelectorAll(s)].map(e => "
                         "Number(e.closest('.cell.margin').dataset.row)))]", CONTROLS)


@pytest.mark.parametrize("width", [1600, 900])
def test_no_control_exists_until_hover_or_focus(view, width):
    view.set_viewport_size({"width": width, "height": 900})
    view.wait_for_timeout(500)  # late layout: web fonts and the toolbar after a resize
    assert view.locator(CONTROLS).count() == 0
    height = view.evaluate("() => document.querySelector(\".cell.source[data-row='1']\").getBoundingClientRect().top + window.scrollY")
    cell(view, 0).hover()
    wait_until(view, "document.querySelector('.row-menu')")
    assert controls_of(view) == [0]
    assert view.locator(".row-menu button.regenerate").is_visible()
    assert view.locator(".bg-marker").count() == 1
    assert view.locator(".version-nav").count() == 0  # one version: no arrows
    after = view.evaluate("() => document.querySelector(\".cell.source[data-row='1']\").getBoundingClientRect().top + window.scrollY")
    assert after == pytest.approx(height)  # the text does not move
    view.mouse.move(600, 10)
    wait_until(view, "!document.querySelector('.row-menu')")


def test_keys_and_clicks_focus_the_paragraph_and_show_its_controls(view):
    cell(view, 2).click()
    view.mouse.move(600, 10)
    assert controls_of(view) == [2]
    view.keyboard.press("k")
    wait_until(view, "document.activeElement.classList.contains('margin')")
    assert len(controls_of(view)) == 1
    for _ in range(6):
        view.keyboard.press("Tab")
        if view.evaluate("() => !!document.activeElement.closest('.row-menu')"):
            break
    assert view.evaluate("() => !!document.activeElement.closest('.row-menu')")


def test_tab_from_the_toolbar_reaches_the_row_actions(view):
    view.locator("#unit-toolbar button").last.focus()
    for _ in range(12):
        view.keyboard.press("Tab")
        if view.evaluate("() => !!document.activeElement.closest('.row-menu')"):
            return
    raise AssertionError("row actions were not reached by Tab")


def test_the_move_line_appears_once_for_a_split_paragraph(view, layout):
    if layout == "focus":
        pytest.skip("focus view has no move line")
    assert view.locator(".continues").count() >= 1
    assert view.locator(".role-note", has_text="Move 2.").count() == 1


def test_lines_are_65_to_75_characters(view):
    sizes = view.evaluate("""() => [...document.querySelectorAll('.cell.source')].map((cell) => {
        const range = document.createRange();
        range.selectNodeContents(cell);
        const lines = new Set([...range.getClientRects()].map((r) => Math.round(r.top / 8))).size;
        return { chars: cell.textContent.length, lines };
    }).filter((x) => x.lines >= 5)""")
    assert sizes
    for x in sizes:
        assert 65 <= x["chars"] / (x["lines"] - 0.5) <= 75, x


def test_flag_marks_stay_visible(view, layout):
    view.evaluate("""async () => {
        const { reader, redrawRow } = await import('/static/js/reader.js');
        reader.rows[0].shown_version.quality = { flags: ['too_close'] };
        redrawRow(0);
    }""")
    assert view.locator(".cell.margin .check-flag").first.is_visible()
