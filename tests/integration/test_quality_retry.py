"""Check -> one retry -> choose the shown version (specs/003 data-model "State of a row"; T017)."""

import asyncio

from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.chunk_render import render_batch, regenerate_sentence
from philreader.render.prompts import UnitContext
from tests.integration.helpers import paid_calls, wait_rows

SOURCE = ("The clockmaker who repairs an old mechanism does not first study its history, but listens patiently "
          "to the way in which its wheels turn against one another.")
NEAR = ("The clockmaker who repairs an old mechanism does not first study its history, but listens patiently "
        "to how its wheels turn against one another.")
GOOD = ("Someone fixing an antique clock starts with their ears. Before learning where it came from, they pay "
        "close attention to how each gear moves the next.")
SECOND = ("A gardener who prunes an old orchard never begins by counting the fruit, but walks slowly among the "
          "trunks and notices where the light falls.")
SECOND_GOOD = "Tending aged apple trees starts with strolling between them to see which spots get sun, not tallying apples."


def preread(*blocks):
    return {"outline": [{"heading": "h", "summary": "s", "blocks": list(blocks)}], "glossary": [],
            "blocks": [{"block": b, "role_note": "r", "background_topic": None} for b in blocks]}


def chunk(label, *texts, covers=None):
    number = label[1:].split(".")[0]
    covers = covers or [[f"s{number}.1"]] * len(texts)
    return {"chunk": label, "sentences": [{"id": f"r{i + 1}", "text": t, "covers": c}
                                          for i, (t, c) in enumerate(zip(texts, covers))], "terms": []}


def respond(fake_client, renders, retries=None):
    """``renders``/``retries``: label -> chunk entry. ``retries`` may be an error record."""
    def responder(req):
        kind, labels = req.meta.get("kind"), req.meta.get("chunks")
        if kind == "preread":
            return preread(*[f"p{i + 1}" for i in range(len(renders))])
        if kind == "render":
            return {"chunks": [renders[x] for x in labels]}
        if kind == "render_feedback":
            table = retries if retries is not None else renders
            if "error" in table:
                return table
            return {"chunks": [table[x] for x in labels]}
        return None
    fake_client.responders.append(responder)


def render(client, text=SOURCE):
    doc = client.post("/api/documents/text", json={"title": "T", "text": text}).json()
    unit_id = doc["reading_unit_id"]
    est = client.post(f"/api/units/{unit_id}/render/estimate", json={"scope": "unit"}).json()
    r = client.post(f"/api/units/{unit_id}/render", json={"estimate_id": est["estimate_id"]})
    assert r.status_code == 202, r.text
    return unit_id, wait_rows(client, unit_id)


def versions(state, chunk_id):
    return [renderings_repo.version_detail(state.db, v["id"])
            for v in renderings_repo.versions_for_chunk(state.db, chunk_id)]


def flags(state, version):
    return quality_repo.get_quality(state.db, version["id"])["flags"]


def feedback_requests(fake_client):
    return [r for r in fake_client.requests if r.meta.get("kind") == "render_feedback"]


def test_a_near_copy_is_retried_once_then_flagged(app_client, fake_client):
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR)})
    _, unit = render(app_client)
    state = app_client.app.state.pr
    row = unit["rows"][0]
    first, retry = versions(state, row["chunk_id"])
    assert retry["based_on_version_id"] == first["id"] and retry["request"]["kind"] == "quality_retry"
    assert row["shown_version"]["id"] == retry["id"]
    assert flags(state, first) == ["too_close"] and flags(state, retry) == ["too_close"]
    assert first["source_text_sha256"] == retry["source_text_sha256"] is not None
    assert len(feedback_requests(fake_client)) == 1
    sent = feedback_requests(fake_client)[0]
    assert "Too close to the source" in sent.messages[2]["content"][0]["text"]
    logged = [c for c in paid_calls(app_client) if c["prompt_id"] == "render_feedback"]
    assert [c["purpose"] for c in logged] == ["render_repair"]
    quality = quality_repo.get_quality(state.db, retry["id"])
    assert quality["inputs"]["instructions_version"] == state.profile().prompt("render_philosophy").version
    assert quality["inputs"]["source_text_sha256"] == retry["source_text_sha256"]


def test_a_retry_that_passes_is_shown_clean_and_the_first_attempt_is_kept(app_client, fake_client):
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR)}, {"c1.1": chunk("c1.1", GOOD)})
    _, unit = render(app_client)
    state = app_client.app.state.pr
    first, retry = versions(state, unit["rows"][0]["chunk_id"])
    assert unit["rows"][0]["shown_version"]["id"] == retry["id"]
    assert flags(state, retry) == [] and flags(state, first) == ["too_close"]


def test_a_clean_rendering_is_not_retried(app_client, fake_client):
    respond(fake_client, {"c1.1": chunk("c1.1", GOOD)})
    _, unit = render(app_client)
    assert len(versions(app_client.app.state.pr, unit["rows"][0]["chunk_id"])) == 1
    assert feedback_requests(fake_client) == []


def test_a_retry_that_does_not_align_shows_the_first_flagged(app_client, fake_client):
    bad = {"chunk": "c1.1", "sentences": [], "terms": []}
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR)}, {"c1.1": bad})
    _, unit = render(app_client)
    state = app_client.app.state.pr
    only, = versions(state, unit["rows"][0]["chunk_id"])
    assert unit["rows"][0]["status"] == "ready" and unit["rows"][0]["shown_version"]["id"] == only["id"]
    assert flags(state, only) == ["too_close"]
    assert quality_repo.get_quality(state.db, only["id"])["retried"] is True


def test_a_failed_retry_call_shows_the_first_as_unverified(app_client, fake_client):
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR)}, {"error": {"kind": "server"}})
    _, unit = render(app_client)
    state = app_client.app.state.pr
    only, = versions(state, unit["rows"][0]["chunk_id"])
    assert unit["rows"][0]["status"] == "ready"
    assert flags(state, only) == ["too_close", "unverified"]


def test_only_failing_rows_of_a_batch_are_retried_and_none_is_ready_early(app_client, fake_client):
    state = app_client.app.state.pr
    seen = []

    def spy(req):
        if req.meta.get("kind") == "render_feedback":
            seen.append([r["status"] for r in state.db.all("SELECT status FROM chunks ORDER BY id")])
        return None

    fake_client.responders.append(spy)
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR), "c2.1": chunk("c2.1", SECOND_GOOD)},
            {"c1.1": chunk("c1.1", GOOD)})
    _, unit = render(app_client, SOURCE + "\n\n" + SECOND)
    assert [r.meta["chunks"] for r in feedback_requests(fake_client)] == [["c1.1"]]
    assert seen[0][0] != "ready" and seen[0][1] == "ready"
    assert [r["status"] for r in unit["rows"]] == ["ready", "ready"]
    assert len(versions(state, unit["rows"][1]["chunk_id"])) == 1


def test_an_identical_rerun_is_served_from_the_cache(app_client, fake_client):
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR)})
    unit_id, unit = render(app_client)
    state = app_client.app.state.pr
    paid, sent = len(paid_calls(app_client)), len(fake_client.requests)
    uc = UnitContext.load(state.db, unit_id)
    preread_row = renderings_repo.latest_preread(state.db, unit_id, status="ready")
    res = asyncio.run(render_batch(state, uc, [unit["rows"][0]["chunk_id"]], preread_row, emit=lambda e: None))
    assert res.cost_usd == 0 and len(fake_client.requests) == sent and len(paid_calls(app_client)) == paid
    assert len(versions(state, unit["rows"][0]["chunk_id"])) == 4


TWO = ("The question concerning Being has been forgotten by those who speak most confidently about things. "
       "A gardener who prunes an old orchard never begins by counting the existential fruit.")
SWAPPED = "People who sound very sure about objects have lost track of what it means to ask about being."
FINE = "Tending aged trees does not start with tallying apples."


def two_sentence_render(client, fake_client, replacement):
    both = chunk("c1.1", SWAPPED, FINE, covers=[["s1.1"], ["s1.2"]])

    def responder(req):
        if req.meta.get("kind") in ("render_sentence", "render_feedback") and req.meta.get("sentence") == "r2":
            return {"chunks": [{"chunk": "c1.1", "terms": [],
                                "sentences": [{"id": "r2", "text": replacement, "covers": ["s1.2"]}]}]}
        return None

    fake_client.responders.append(responder)
    respond(fake_client, {"c1.1": both})
    unit_id, unit = render(client, TWO)
    state = client.app.state.pr
    row = unit["rows"][0]
    before = len(feedback_requests(fake_client))
    asyncio.run(regenerate_sentence(state, row["chunk_id"], row["shown_version"]["sentences"][1]["id"],
                                    emit=lambda e: None))
    return state, row["chunk_id"], len(feedback_requests(fake_client)) - before


def test_sentence_regeneration_does_not_retry_for_an_old_failure(app_client, fake_client):
    state, chunk_id, retries = two_sentence_render(app_client, fake_client, "Looking after old trees does not begin with sums.")
    assert retries == 0
    latest = versions(state, chunk_id)[-1]
    assert flags(state, latest) == ["term_changed"]


def test_sentence_regeneration_retries_a_failure_in_the_new_sentence(app_client, fake_client):
    state, chunk_id, retries = two_sentence_render(
        app_client, fake_client, "Looking after old trees does not begin with counting existentiell apples.")
    assert retries == 1
    latest = versions(state, chunk_id)[-1]
    assert latest["request"]["kind"] == "quality_retry"


def retried_once(client, fake_client, source, first, second):
    respond(fake_client, {"c1.1": first}, {"c1.1": second})
    _, unit = render(client, source)
    state = client.app.state.pr
    before, after = versions(state, unit["rows"][0]["chunk_id"])
    assert len(feedback_requests(fake_client)) == 1
    return (flags(state, before), flags(state, after),
            feedback_requests(fake_client)[0].messages[2]["content"][0]["text"])


def with_notes(entry, **arrays):
    return {**entry, **arrays}


def test_a_missing_gloss_on_a_foreign_word_is_retried(app_client, fake_client):
    source = "Those who farm the land say colo of a field that they look after through the whole year."
    said = "Farmers have their own verb, colo, for the plot they keep an eye on all year round."
    note = {"rendered_sentence": "r1", "rendered": "colo", "source_sentence": "s1.1", "source": "colo",
            "gloss": "Latin: I cultivate"}
    before, after, sent = retried_once(app_client, fake_client, source, chunk("c1.1", said),
                                       with_notes(chunk("c1.1", said), glosses=[note]))
    assert before == ["missing_gloss"] and after == []
    assert 'keep "colo"' in sent


def test_an_unreported_reading_is_retried(app_client, fake_client):
    source = "Every careful person knows that the harvest wiH come when the summer weather has been kind."
    said = "Anyone paying attention understands: given a mild summer, the crops will arrive."
    note = {"rendered_sentence": "r1", "rendered": "will", "source_sentence": "s1.1", "source": "wiH",
            "read_as": "will"}
    before, after, sent = retried_once(app_client, fake_client, source, chunk("c1.1", said),
                                       with_notes(chunk("c1.1", said), readings=[note]))
    assert before == ["unmarked_reading"] and after == []
    assert 'the source has "wiH"' in sent


def test_a_swapped_term_is_retried(app_client, fake_client):
    source = "Nobody can settle an existential question merely by looking it up in a very thick book."
    swapped = "No hefty volume will answer what is existentiell for you, however long you search it."
    kept = "No hefty volume will answer an existential puzzle for you, however long you search it."
    before, after, sent = retried_once(app_client, fake_client, source, chunk("c1.1", swapped), chunk("c1.1", kept))
    assert before == ["term_changed"] and after == []
    assert 'expected "existential"' in sent


# --- specs/004: paragraph role and notes across retries, edits and regeneration -------------------


def note_on(text, sentence="s1.1", note="Something the reader may not know."):
    return {"kind": "term_sense", "source_sentence": sentence, "source": text, "text": note, "disputed": False,
            "ref_hint": ""}


def noted(entry, *notes, role="Sets up the comparison."):
    return {**entry, "notes": list(notes), "role_in_paragraph": role}


def said(version):
    return version["role_in_paragraph"], [n["text"] for n in version["notes"]]


def test_a_retry_stores_its_own_notes_and_dropped_notes_are_counted(app_client, fake_client):
    first = noted(chunk("c1.1", NEAR), note_on("history", note="First."), role="First role.")
    second = noted(chunk("c1.1", GOOD), note_on("history", note="Second."),
                   note_on("words that are not there"), role=NEAR)  # copied wording: checks ignore it
    respond(fake_client, {"c1.1": first}, {"c1.1": second})
    _, unit = render(app_client)
    state = app_client.app.state.pr
    before, after = versions(state, unit["rows"][0]["chunk_id"])
    assert said(before) == ("First role.", ["First."])
    assert said(after) == (NEAR, ["Second."])
    record = quality_repo.get_quality(state.db, after["id"])
    assert record["dropped_notes"] == 1
    assert flags(state, after) == []


def test_reader_edits_and_sentence_regeneration_keep_the_base_notes_and_role(app_client, fake_client):
    both = noted(chunk("c1.1", GOOD, FINE, covers=[["s1.1"], ["s1.2"]]), note_on("Being", note="Kept."))
    replaced = noted({"chunk": "c1.1", "terms": [], "sentences": [
        {"id": "r2", "text": "Looking after old trees does not begin with sums.", "covers": ["s1.2"]}]},
        note_on("fruit", "s1.2", note="Ignored."), role="Ignored role.")

    def responder(req):
        if req.meta.get("kind") == "render_sentence":
            return {"chunks": [replaced]}
        return None

    fake_client.responders.append(responder)
    respond(fake_client, {"c1.1": both})
    _, unit = render(app_client, TWO)
    state = app_client.app.state.pr
    row = unit["rows"][0]
    base = row["shown_version"]
    assert said(base) == ("Sets up the comparison.", ["Kept."])
    edit = app_client.post(f"/api/chunks/{row['chunk_id']}/versions", json={
        "based_on_version_id": base["id"],
        "sentence_edits": [{"rendered_sentence_id": base["sentences"][0]["id"], "text": "My own words."}]})
    assert edit.status_code in (200, 201), edit.text
    edited = versions(state, row["chunk_id"])[-1]
    assert said(edited) == said(base)
    asyncio.run(regenerate_sentence(state, row["chunk_id"], edited["sentences"][1]["id"], emit=lambda e: None))
    latest = versions(state, row["chunk_id"])[-1]
    assert latest["id"] != edited["id"]
    assert said(latest) == said(base)
    assert [n["provenance_call_id"] for n in latest["notes"]] == [n["provenance_call_id"] for n in renderings_repo.version_detail(state.db, base["id"])["notes"]]
