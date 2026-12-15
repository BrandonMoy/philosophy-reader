"""Layout and speed of the focus view (specs/004 SC-001, SC-005)."""

import pytest

from tests.ui.conftest import render_unit, seed_text_document, set_settings, wait_until

pytestmark = pytest.mark.ui

PARAGRAPHS = 14
PER_PARAGRAPH = 5
TEXT = "\n\n".join(
    " ".join(f"In paragraph {p} the sentence numbered {s} goes on long enough to wrap over more than one line of "
             "the reading column, as sentences in such books do." for s in range(1, PER_PARAGRAPH + 1))
    for p in range(1, PARAGRAPHS + 1))


@pytest.fixture(scope="module")
def long_unit(live_server):
    def respond(req):
        kind = req.meta.get("kind")
        if kind == "preread":
            return {"outline": [{"heading": "h", "summary": "s",
                                 "blocks": [f"p{i}" for i in range(1, PARAGRAPHS + 1)]}], "glossary": [],
                    "blocks": [{"block": f"p{i}", "role_note": "r", "background_topic": None}
                               for i in range(1, PARAGRAPHS + 1)]}
        if kind in ("render", "render_feedback"):
            chunks = []
            for label in req.meta["chunks"]:
                number = label[1:].split(".")[0]
                chunks.append({"chunk": label, "terms": [], "notes": [], "role_in_paragraph": "", "sentences": [
                    {"id": f"r{s}", "text": f"Plain words {number} part {s}.", "covers": [f"s{number}.{s}"]}
                    for s in range(1, PER_PARAGRAPH + 1)]})
            return {"chunks": chunks}
        return None

    live_server.client.responders.insert(0, respond)
    doc = seed_text_document(live_server, "A long chapter", TEXT)
    render_unit(live_server, doc["reading_unit_id"])
    live_server.client.responders.remove(respond)
    return doc["reading_unit_id"]


def open_at(page, live_server, unit_id, motion):
    set_settings(live_server, reader_layout="focus", last_position=None, focus__open_levels=[])
    page.set_viewport_size({"width": 1366, "height": 768})
    page.emulate_media(reduced_motion=motion)
    page.reload()
    page.wait_for_selector("body[data-ready='1']")
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".focus-grid .cell.source .sentence.active")


# What lies on top of the focused sentence, sampled along each of its lines, and whether panel or controls
# overlap the source column.
COVERED_JS = """() => {
  const span = document.querySelector('.sentence.active');
  const problems = [];
  for (const r of span.getClientRects()) {
    for (const x of [r.left + 3, r.left + r.width / 2, r.right - 3]) {
      const top = document.elementFromPoint(x, r.top + r.height / 2);
      if (!top || !span.contains(top)) problems.push(`covered at ${Math.round(x)},${Math.round(r.top)}`);
    }
  }
  const column = document.querySelector('.focus-grid .cell.source').getBoundingClientRect();
  for (const e of document.querySelectorAll('#focus-panel, .row-controls-box:not(:empty)')) {
    const b = e.getBoundingClientRect();
    if (b.width && b.left < column.right && b.right > column.left) problems.push(`${e.className} over the column`);
  }
  return problems;
}"""


def test_every_sentence_can_be_focused_with_nothing_over_the_text(page, live_server, long_unit):
    open_at(page, live_server, long_unit, "reduce")
    seen = []
    for i in range(PARAGRAPHS * PER_PARAGRAPH):
        if i:
            page.keyboard.press("j")
        seen.append(page.evaluate("() => document.querySelector('.sentence.active').dataset.sid"))
        assert page.evaluate(COVERED_JS) == [], f"sentence {i + 1}"
    assert len(set(seen)) == PARAGRAPHS * PER_PARAGRAPH
    assert page.errors == []


def test_a_cached_focus_move_updates_within_100ms(page, live_server, long_unit):
    open_at(page, live_server, long_unit, "no-preference")
    for _ in range(PER_PARAGRAPH + 1):  # the last move crosses into the next paragraph
        result = page.evaluate("""() => {
            const state = () => [document.querySelector('.sentence.active').dataset.sid,
              document.querySelector('#focus-panel .rendering-text').textContent];
            const before = state();
            const start = performance.now();
            document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'j', bubbles: true }));
            document.body.getBoundingClientRect();
            const after = state();
            return { ms: performance.now() - start, moved: after[0] !== before[0], redrawn: after[1] !== before[1] };
        }""")
        assert result["moved"] and result["redrawn"] and result["ms"] < 100, result
    wait_until(page, "document.querySelector('.row.para-focus .cell.source').textContent.includes('paragraph 2')")
    assert page.errors == []


def test_reduced_motion_has_no_transitions(page, live_server, long_unit):
    open_at(page, live_server, long_unit, "reduce")
    assert page.evaluate("""() => ['.focus-grid .sentence', '.focus-grid .cell.source']
        .map(s => getComputedStyle(document.querySelector(s)).transitionProperty)""") == ["none", "none"]
    assert page.evaluate("""() => Math.max(...[...document.querySelectorAll('#focus-panel, #focus-panel *')]
        .map(e => Math.max(...getComputedStyle(e).transitionDuration.split(',').map(parseFloat))))""") <= 0.001
