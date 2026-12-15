"""Notes beside the focus view (specs/004 US2, contracts/ui-focus-view.md panel item 2)."""

import pytest

from philreader.db.repo import quality_checks as quality_repo
from tests.ui.conftest import render_unit, seed_text_document, set_settings, wait_until

pytestmark = pytest.mark.ui

TEXT = ("The authentic self is not the isolated self. It hears a call that nobody utters, and the call says "
        "nothing about the world.\n\n"
        "What the word conscience names here is older than any morality. We return to it below.\n\n"
        "A third paragraph of {title} closes the matter without adding to it.")

NOTES = {
    "c1.1": [
        {"kind": "term_sense", "source_sentence": "s1.1", "source": "authentic",
         "text": "Here: owned by oneself, not sincere.", "disputed": False, "ref_hint": ""},
        {"kind": "etymology", "source_sentence": "s1.1", "source": "isolated",
         "text": "From the word for an island.", "disputed": True, "ref_hint": ""},
        {"kind": "ambiguity", "source_sentence": "s1.2", "source": "nobody utters",
         "text": "No one says it, or no particular person does.", "disputed": False, "ref_hint": ""},
        {"kind": "cross_reference", "source_sentence": "s1.2", "source": "call",
         "text": "Taken up again later.", "disputed": False, "ref_hint": "p3"},
    ],
    "c2.1": [],
    "c3.1": [],
}


def rendering(labels, sources, with_role=True):
    chunks = []
    for label in labels:
        number = label[1:].split(".")[0]
        entry = {"chunk": label, "terms": [],
                 "sentences": [{"id": f"r{i + 1}", "text": f"Plain {label} {i + 1}.", "covers": [s]}
                               for i, s in enumerate(sources[number])]}
        if with_role:
            entry.update(role_in_paragraph="Makes a claim.", notes=NOTES[label])
        chunks.append(entry)
    return {"chunks": chunks}


SOURCES = {"1": ["s1.1", "s1.2"], "2": ["s2.1", "s2.2"], "3": ["s3.1"]}


def seed(live_server, title, with_role):
    doc = seed_text_document(live_server, title, TEXT.replace("{title}", title))

    def respond(req):
        if req.meta.get("kind") == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1", "p2", "p3"]}], "glossary": [],
                    "blocks": [{"block": f"p{i}", "role_note": "r", "background_topic": None} for i in (1, 2, 3)]}
        if req.meta.get("kind") in ("render", "render_feedback"):
            return rendering(req.meta["chunks"], SOURCES, with_role)
        return None

    live_server.client.responders.insert(0, respond)
    try:
        render_unit(live_server, doc["reading_unit_id"])
    finally:
        live_server.client.responders.remove(respond)
    return doc["reading_unit_id"]


@pytest.fixture(scope="module")
def noted_unit(live_server):
    return seed(live_server, "Notes", with_role=True)


@pytest.fixture(scope="module")
def other_unit(live_server):
    return seed(live_server, "Elsewhere", with_role=True)


@pytest.fixture(scope="module")
def old_unit(live_server):
    return seed(live_server, "Before notes", with_role=False)


@pytest.fixture
def reading(page, live_server):
    set_settings(live_server, reader_layout="focus", last_position=None, overlays={"notes": True, "glosses": True})
    page.emulate_media(reduced_motion="reduce")
    page.reload()
    page.wait_for_selector("body[data-ready='1']")
    yield page
    assert page.errors == []


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".focus-grid .cell.source .sentence.active")


def highlighted(page) -> str:
    return page.evaluate("() => { const h = CSS.highlights.get('note-words'); return h ? [...h].join('') : ''; }")


def test_notes_show_kind_text_label_and_disputed_and_highlight_their_words(reading, noted_unit):
    open_unit(reading, noted_unit)
    notes = reading.locator(".focus-notes")
    text = notes.text_content()
    assert "Interpretation · AI-generated" in text
    assert "Term sense" in text and "Here: owned by oneself, not sincere." in text
    assert notes.locator(".note").count() == 2
    assert notes.locator(".note[data-kind='etymology'] .note-disputed").count() == 1
    assert notes.locator(".note[data-kind='term_sense'] .note-disputed").count() == 0
    notes.locator(".note").nth(0).hover()
    assert highlighted(reading) == "authentic"
    notes.locator(".note").nth(1).focus()  # keyboard
    assert highlighted(reading) == "isolated"
    reading.locator(".unit-header h1").click()
    wait_until(reading, "!CSS.highlights.get('note-words')")


def test_a_sentence_without_notes_shows_nothing(reading, noted_unit):
    open_unit(reading, noted_unit)
    for _ in range(2):
        reading.keyboard.press("j")
    wait_until(reading, "document.querySelector('.sentence.active').textContent.startsWith('What the word')")
    assert reading.locator(".focus-notes").count() == 0


def test_n_hides_and_shows_notes(reading, noted_unit):
    open_unit(reading, noted_unit)
    reading.keyboard.press("n")
    reading.locator(".focus-notes").wait_for(state="hidden")
    reading.keyboard.press("n")
    reading.locator(".focus-notes").wait_for(state="visible")


def test_a_cross_reference_jumps_and_back_returns(reading, noted_unit):
    open_unit(reading, noted_unit)
    reading.keyboard.press("j")
    wait_until(reading, "document.querySelector('.sentence.active').textContent.startsWith('It hears')")
    reading.get_by_role("button", name="Go to p3").click()
    wait_until(reading, "document.querySelector('.sentence.active').textContent.startsWith('A third')")
    reading.keyboard.press("Backspace")
    wait_until(reading, "document.querySelector('.sentence.active').textContent.startsWith('It hears')")
    reading.get_by_role("button", name="Go to p3").click()
    reading.locator(".focus-back").click()
    wait_until(reading, "document.querySelector('.sentence.active').textContent.startsWith('It hears')")
    assert reading.locator(".focus-back").count() == 0


def test_a_cross_reference_into_another_unit_and_back(reading, noted_unit, other_unit):
    open_unit(reading, noted_unit)
    reading.evaluate("""async (unit) => {
        const { reader, redrawRow } = await import('/static/js/reader.js');
        reader.rows[0].shown_version.notes.find((n) => n.kind === 'cross_reference').ref =
          { unit_id: unit, block_id: null, label: '§9' };
        redrawRow(0);
    }""", other_unit)
    reading.keyboard.press("j")
    reading.get_by_role("button", name="Go to §9").click()
    wait_until(reading, f"location.hash.endsWith('{other_unit}') && document.querySelector('.sentence.active')"
                        "?.textContent.startsWith('The authentic self')")
    reading.keyboard.press("Backspace")
    wait_until(reading, f"location.hash.endsWith('{noted_unit}') && !!document.querySelector('.sentence.active')"
                        " && document.querySelector('.sentence.active').textContent.startsWith('It hears')")


def test_older_renderings_offer_notes(reading, old_unit):
    open_unit(reading, old_unit)
    assert reading.locator(".focus-notes .add-notes-row").text_content() == "Add notes (regenerate)"
    cue = reading.locator(".notes-cue")
    assert "3 rows were rendered without notes" in cue.text_content()
    cue.get_by_role("button", name="Add notes").click()
    dialog = reading.locator("#estimate-dialog")
    dialog.wait_for()
    assert "$" in dialog.text_content() and "3 rows" in dialog.text_content()
    dialog.get_by_role("button", name="Cancel").click()


def test_an_older_ambiguity_appears_without_a_highlight(reading, live_server, old_unit):
    with live_server.http() as h:
        row = h.get(f"/api/units/{old_unit}").json()["rows"][2]
    sentence = row["shown_version"]["sentences"][0]
    quality_repo.insert_annotations(live_server.state.db, row["shown_version"]["id"], [
        {"kind": "ambiguity", "source_sentence_id": row["source"]["sentences"][0]["id"], "sentence_index": 0,
         "r_start": 0, "r_end": 5, "gloss": "this can mean one of two things"}], [sentence["id"]])
    open_unit(reading, old_unit)
    reading.locator(".cell.source .sentence", has_text="A third").click()
    note = reading.locator(".focus-notes .note[data-kind='ambiguity']")
    note.hover()
    assert "this can mean one of two things" in note.text_content()
    assert highlighted(reading) == ""


def test_side_by_side_marks_the_ambiguity_after_its_words(reading, noted_unit):
    open_unit(reading, noted_unit)
    reading.keyboard.press("w")
    reading.wait_for_selector(".cell.source .ambiguity")
    before = reading.evaluate("""() => {
        const mark = document.querySelector('.cell.source .ambiguity');
        const range = document.createRange();
        range.setStart(mark.closest('.cell'), 0);
        range.setEndBefore(mark);
        return range.toString();
    }""")
    assert before.endswith("nobody utters")
    reading.keyboard.press("6")
    reading.locator(".cell.source .ambiguity").wait_for(state="hidden")
    reading.keyboard.press("6")
    reading.locator(".cell.source .ambiguity").wait_for(state="visible")
