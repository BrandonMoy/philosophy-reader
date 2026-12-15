"""Focus view: one sentence at a time (specs/004 US1, contracts/ui-focus-view.md)."""

import pytest

from tests.conftest import ROOT
from tests.ui.conftest import render_unit, seed_text_document, set_settings, wait_until

pytestmark = pytest.mark.ui

TEXT = (ROOT / "tests" / "fixtures" / "texts" / "focus_chapter.txt").read_text(encoding="utf-8")
ACTIVE = "document.querySelector('.cell.source .sentence.active')"
DEFAULTS = {"reader_layout": "focus", "focus__dim_sentence": 0.55, "focus__dim_paragraph": 0.3,
            "last_position": None, "focus_mode": False, "view_mode": "paragraph"}


@pytest.fixture(scope="module")
def focus_unit(live_server):
    doc = seed_text_document(live_server, "The Room", TEXT)
    unit_id = doc["reading_unit_id"]
    with live_server.http() as h:
        rows = h.get(f"/api/units/{unit_id}").json()["rows"]
    sources = [[s["label"] for s in r["source"]["sentences"]] for r in rows]
    labels = [f"c{i + 1}.1" for i in range(len(rows))]

    def entry(label):
        i = labels.index(label)
        covers = [[x] for x in sources[i]]
        if len(covers) >= 3:
            covers = [covers[0], covers[1] + covers[2], *covers[3:]]
        return {"chunk": label, "terms": [], "notes": [], "role_in_paragraph": "",
                "sentences": [{"id": f"r{n + 1}", "text": f"Plain words {label} part {n + 1}.", "covers": c}
                              for n, c in enumerate(covers)]}

    def respond(req):
        kind = req.meta.get("kind")
        if kind == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": [f"p{i + 1}" for i in range(len(rows))]}],
                    "glossary": [], "blocks": [{"block": f"p{i + 1}", "role_note": "r", "background_topic": None}
                                               for i in range(len(rows))]}
        if kind in ("render", "render_feedback"):
            return {"chunks": [entry(x) for x in req.meta["chunks"]]}
        return None

    live_server.client.responders.append(respond)
    render_unit(live_server, unit_id)
    live_server.client.responders.remove(respond)
    return unit_id


@pytest.fixture
def view(page, live_server, focus_unit):
    set_settings(live_server, **DEFAULTS)
    page.emulate_media(reduced_motion="reduce")  # no fades, so computed opacity is the final one
    page.reload()
    page.wait_for_selector("body[data-ready='1']")
    open_unit(page, focus_unit)
    yield page
    set_settings(live_server, **DEFAULTS)
    assert page.errors == []


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".focus-grid .cell.source .sentence.active")


def active(page) -> str:
    return page.evaluate(f"() => {ACTIVE}.textContent")


def opacity(page, selector: str) -> float:
    return page.evaluate("s => Number(getComputedStyle(document.querySelector(s)).opacity)", selector)


def sentences(page) -> list[str]:
    return page.evaluate("() => [...document.querySelectorAll('.cell.source .sentence')].map(e => e.textContent)")


def focus_on(page, start: str):
    page.locator(".cell.source .sentence", has_text=start).first.click()
    wait_until(page, f"{ACTIVE}.textContent.startsWith({start!r})")


def test_focus_view_is_the_default_with_the_first_sentence_focused(view):
    assert view.locator(".cell.rendering").count() == 0
    assert view.locator(".focus-grid .cell.source").count() > 3
    assert active(view) == sentences(view)[0]
    assert sentences(view)[0].startswith("§ 1")  # headings are in the column too
    view.locator("#focus-panel").wait_for(state="visible")
    assert "Plain-English rendering — AI-generated" in view.locator("#focus-panel").text_content()


def test_keys_move_one_sentence_across_paragraphs_and_click_focuses(view):
    all_ = sentences(view)
    for i, key in enumerate(["j", "ArrowDown", "j", "j", "j", "j"]):
        view.keyboard.press(key)
        wait_until(view, f"{ACTIVE}.textContent === {all_[i + 1]!r}")
    for key in ["k", "ArrowUp"]:
        view.keyboard.press(key)
    wait_until(view, f"{ACTIVE}.textContent === {all_[4]!r}")
    focus_on(view, "Water is in a glass")
    assert "part" in view.locator("#focus-panel .rendering-text").inner_text()


def test_the_covered_run_is_lit_and_the_active_sentence_marked(view):
    focus_on(view, "A room is not first")
    view.keyboard.press("j")
    wait_until(view, f"{ACTIVE}.textContent.startsWith('We come into it')")
    run = view.locator(".cell.source .sentence.in-run")
    assert run.count() == 2
    assert view.locator(".cell.source .sentence.active").count() == 1
    assert view.locator("#focus-panel .rendering-text .sentence").count() == 1
    view.keyboard.press("j")  # inside the run: the same rendering stays
    wait_until(view, f"{ACTIVE}.textContent.startsWith('The chair is for')")
    assert run.count() == 2
    assert view.locator("#focus-panel .rendering-text").inner_text().endswith("part 2.")


def test_two_dimming_levels_apply_persist_and_d_removes_them(view, live_server, focus_unit):
    focus_on(view, "A room is not first")
    other = ".row.para-other .cell.source"
    rest = ".row.para-focus .cell.source .sentence:not(.in-run)"
    assert opacity(view, other) == pytest.approx(0.3)
    assert opacity(view, rest) == pytest.approx(0.55)
    assert opacity(view, ".sentence.active") == 1
    view.locator(".dim-controls summary").click()
    view.locator("#dim-sentence").fill("0.8")
    view.locator("#dim-paragraph").fill("0.5")
    wait_until(view, f"getComputedStyle(document.querySelector('{rest}')).opacity === '0.8'")
    with live_server.http() as h:
        for _ in range(50):
            s = h.get("/api/settings").json()
            if (s["focus.dim_sentence"], s["focus.dim_paragraph"]) == (0.8, 0.5):
                break
            view.wait_for_timeout(50)
    view.reload()
    view.wait_for_selector("body[data-ready='1']")
    view.wait_for_selector(".sentence.active")
    focus_on(view, "A room is not first")
    wait_until(view, f"getComputedStyle(document.querySelector('{other}')).opacity === '0.5'")
    view.keyboard.press("d")
    wait_until(view, f"getComputedStyle(document.querySelector('{other}')).opacity === '1'")
    wait_until(view, f"getComputedStyle(document.querySelector('{rest}')).opacity === '1'")
    view.keyboard.press("d")
    wait_until(view, f"getComputedStyle(document.querySelector('{other}')).opacity === '0.5'")


def test_escape_releases_focus_and_j_or_a_click_takes_it_again(view):
    focus_on(view, "Water is in a glass")
    view.keyboard.press("Escape")
    wait_until(view, "!document.querySelector('.sentence.active')")
    view.locator("#focus-panel").wait_for(state="hidden")
    wait_until(view, "getComputedStyle(document.querySelector('.focus-grid .cell.source')).opacity === '1'")
    view.keyboard.press("j")
    wait_until(view, f"{ACTIVE} && {ACTIVE}.textContent.startsWith('Water is in a glass')")
    view.keyboard.press("Escape")
    focus_on(view, "A room is not first")
    view.locator("#focus-panel").wait_for(state="visible")


def test_w_keeps_the_sentence_both_ways(view):
    focus_on(view, "A person who is in a room")
    view.keyboard.press("w")
    view.wait_for_selector(".reader-grid:not(.focus-grid) .cell.rendering")
    assert view.locator("#focus-panel").count() == 0
    row = view.locator(".row-current .cell.source").inner_text()
    assert "A person who is in a room" in row
    view.keyboard.press("w")
    wait_until(view, f"{ACTIVE} && {ACTIVE}.textContent.startsWith('A person who is in a room')")
    view.keyboard.press("w")
    view.wait_for_selector(".cell.rendering")
    view.keyboard.press("j")  # side-by-side moves by row, and focus view follows the row
    view.keyboard.press("w")
    wait_until(view, f"{ACTIVE} && {ACTIVE}.textContent.startsWith('Suppose the chair breaks')")


def test_the_position_is_kept_between_visits(view, focus_unit):
    focus_on(view, "Suppose the chair breaks")
    view.wait_for_timeout(700)
    view.reload()
    view.wait_for_selector("body[data-ready='1']")
    view.wait_for_selector(".sentence.active")
    assert active(view).startswith("Suppose the chair breaks")


def test_a_very_long_sentence_scrolls_into_view_from_its_start(view):
    view.set_viewport_size({"width": 1366, "height": 300})
    focus_on(view, "A room is not first")
    for _ in range(len(sentences(view))):
        view.keyboard.press("j")
    top = view.evaluate(f"() => {ACTIVE}.getClientRects()[0].top")
    assert 0 <= top < 200


def test_panel_states(view, live_server, focus_unit):
    """Ready, flagged, failed, out of date, and not yet rendered."""
    panel = view.locator("#focus-panel")
    states = view.evaluate("""async () => {
        const { reader, redrawRow } = await import('/static/js/reader.js');
        const rows = reader.rows;
        rows[1].shown_version.quality = { flags: ['too_close'] };
        rows[2].stale = true;
        rows[3].status = 'failed'; rows[3].failure_reason = 'The answer did not align.'; rows[3].shown_version = null;
        rows[4].status = 'none'; rows[4].shown_version = null;
        rows.forEach((_, i) => redrawRow(i));
        return rows.map((r) => r.source.sentences[0].id);
    }""")

    def go(i):
        view.locator(f".cell.source .sentence[data-sid='{states[i]}']").click()

    go(1)
    assert "Too close to source" in panel.inner_text()
    go(2)
    assert "Out of date" in panel.inner_text()
    go(3)
    assert "The answer did not align." in panel.inner_text()
    assert panel.locator("button.retry").count() == 1
    go(4)
    assert panel.locator("button.render-offer").count() == 1
    assert panel.locator(".rendering-text").count() == 0


def test_page_markers_and_correction_marks_are_in_the_source_column(view):
    view.evaluate("""async () => {
        const { reader, redrawRow } = await import('/static/js/reader.js');
        const row = reader.rows[1];
        row.page = { file_index: 0, display: '12' };
        row.source.marks = [{ id: 'm', kind: 'corrected', start: 2, end: 6, original: 'rooom',
                              confidence: 'high', ai_generated: true, note: '' }];
        redrawRow(1);
    }""")
    assert view.locator(".focus-grid .page-marker").first.inner_text().startswith("p. 12")
    assert view.locator(".focus-grid .cell.source .mark.corrected").count() == 1


def test_the_side_panel_takes_the_focus_panels_place(view):
    view.set_viewport_size({"width": 1366, "height": 768})
    grid = view.locator(".focus-grid").bounding_box()
    panel = view.locator("#focus-panel").bounding_box()
    assert grid["x"] + grid["width"] <= panel["x"] and panel["x"] + panel["width"] <= 1366
    view.keyboard.press("i")  # check results open in the side panel
    view.locator("#side-panel").wait_for(state="visible")
    view.locator("#focus-panel").wait_for(state="hidden")
    view.keyboard.press("Escape")
    view.locator("#focus-panel").wait_for(state="visible")
    assert view.locator(".sentence.active").count() == 1  # Esc closed the panel; it did not release focus
