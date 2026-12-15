"""Check results, glosses, readings, and notes in the reading API (specs/003 contracts/http-api.md)."""

from philreader.db.repo import quality_checks as quality_repo
from tests.integration.helpers import wait_rows
from tests.integration.test_quality_retry import GOOD, NEAR, SOURCE, chunk, render, respond

TEXT = ("The facticity of the matter is that we say colo of a field, and this wiH be seen by anyone who looks.\n\n"
        "Again the facticity of it is plain to any person who has ever tended a small plot of ground.")
ONE = ("Its facticity, to put it simply: farmers use colo for a field, as any onlooker will notice.")
TWO = ("Once more, anybody who has looked after a little patch of soil can see its facticity clearly.")


def responses(fake_client):
    def sentence(label, text):
        number = label[1:].split(".")[0]
        return {"id": "r1", "text": text, "covers": [f"s{number}.1"]}

    def term(label, source="facticity"):
        number = label[1:].split(".")[0]
        return {"entry": "g1", "rendered_sentence": "r1", "rendered": source, "source_sentence": f"s{number}.1",
                "source": source}

    def note(rendered, source, **extra):
        return {"rendered_sentence": "r1", "rendered": rendered, "source_sentence": "s1.1", "source": source, **extra}

    chunks = {
        "c1.1": {"chunk": "c1.1", "sentences": [sentence("c1.1", ONE)], "terms": [term("c1.1")],
                 "glosses": [note("colo", "colo", gloss="Latin: I cultivate")],
                 "readings": [note("will", "wiH", read_as="will")]},
        "c2.1": {"chunk": "c2.1", "sentences": [sentence("c2.1", TWO)], "terms": [term("c2.1")]},
    }

    def responder(req):
        if req.meta.get("kind") == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1", "p2"]}],
                    "glossary": [{"term": "facticity", "surface_forms": ["facticity"], "rendered_as": "facticity",
                                  "gloss": "the fact of already being somewhere"}],
                    "blocks": [{"block": b, "role_note": "r", "background_topic": None} for b in ("p1", "p2")]}
        return {"chunks": [chunks[x] for x in req.meta["chunks"]]}

    fake_client.responders.append(responder)


def spans(version, items, field="r_start"):
    texts = {s["id"]: s["text"] for s in version["sentences"]}
    return [texts[i["rendered_sentence_id"]][i["r_start"]:i["r_end"]] for i in items]


def test_shown_version_carries_quality_glosses_readings_and_notes(app_client, fake_client):
    responses(fake_client)
    unit_id, unit = render(app_client, TEXT)
    one, two = (r["shown_version"] for r in unit["rows"])
    assert one["quality"] == {"flags": [], "checked": True}
    assert spans(one, one["glosses"]) == ["facticity", "colo"]
    assert [g["source"] for g in one["glosses"]] == ["glossary_ai", "model"]
    assert one["glosses"][1]["text"] == "Latin: I cultivate"
    assert spans(one, one["readings"]) == ["will"]
    assert (one["readings"][0]["source"], one["readings"][0]["read_as"]) == ("wiH", "will")
    assert one["ambiguities"] == []      # ambiguity is a note now (specs/004); old annotations are still shown
    # A new paragraph glosses the term again.
    assert spans(two, two["glosses"]) == ["facticity"]
    # The same fields come from every place a version is sent.
    row = unit["rows"][0]
    single = app_client.get(f"/api/chunks/{row['chunk_id']}/versions/{one['id']}").json()
    assert {k: single[k] for k in ("quality", "glosses", "readings", "ambiguities")} == \
           {k: one[k] for k in ("quality", "glosses", "readings", "ambiguities")}


def test_a_glossary_edit_changes_the_gloss_shown_without_rendering_again(app_client, fake_client):
    responses(fake_client)
    unit_id, unit = render(app_client, TEXT)
    sent = len(fake_client.requests)
    doc_id = unit["unit"]["document_id"]
    entry = app_client.get(f"/api/documents/{doc_id}/glossary").json()[0]
    app_client.patch(f"/api/glossary/{entry['entry_id']}", json={"gloss": "my own words"})
    again = app_client.get(f"/api/units/{unit_id}").json()["rows"][0]["shown_version"]
    assert again["glosses"][0]["text"] == "my own words" and again["glosses"][0]["source"] == "glossary_user"
    assert len(fake_client.requests) == sent


def test_quality_record_endpoint(app_client, fake_client):
    respond(fake_client, {"c1.1": chunk("c1.1", NEAR)})
    _, unit = render(app_client, SOURCE)
    version = unit["rows"][0]["shown_version"]
    assert version["quality"] == {"flags": ["too_close"], "checked": True}
    body = app_client.get(f"/api/versions/{version['id']}/quality").json()
    assert body["flags"] == ["too_close"] and body["overlap"] > 0.7 and body["overlap_threshold"] == 0.7
    for key in ("waiver", "length_ratio", "missing_glosses", "violations", "ordinary_sense", "not_foreign",
                "covers_uncertain", "unreported_reading", "unglossed_entries", "inputs"):
        assert key in body
    assert [a["flags"] for a in body["attempts"]] == [["too_close"], ["too_close"]]
    assert [a["seq"] for a in body["attempts"]] == [1, 2]
    assert app_client.get("/api/versions/nope/quality").status_code == 404


def test_term_names_are_resolved_in_the_record(app_client, fake_client):
    responses(fake_client)

    def strip_terms(req):
        if req.meta.get("kind") in ("render", "render_feedback"):
            out = []
            for label in req.meta["chunks"]:
                n = label[1:].split(".")[0]
                out.append({"chunk": label, "sentences": [
                    {"id": "r1", "text": "Anyone can see how things already stand there.", "covers": [f"s{n}.1"]}],
                    "terms": []})
            return {"chunks": out}
        return None

    fake_client.responders.insert(0, strip_terms)
    _, unit = render(app_client, TEXT)
    version = unit["rows"][1]["shown_version"]
    assert "missing_gloss" in version["quality"]["flags"]
    body = app_client.get(f"/api/versions/{version['id']}/quality").json()
    assert body["missing_glosses"][0]["term"] == "facticity"


def test_a_reader_edit_is_checked_and_keeps_annotations(app_client, fake_client):
    responses(fake_client)
    unit_id, unit = render(app_client, TEXT)
    row = unit["rows"][0]
    version = row["shown_version"]
    sentence = version["sentences"][0]
    r = app_client.post(f"/api/chunks/{row['chunk_id']}/versions", json={
        "based_on_version_id": version["id"],
        "sentence_edits": [{"rendered_sentence_id": sentence["id"], "text": "So: " + sentence["text"]}]})
    assert r.status_code == 201, r.text
    edited = r.json()["version"]
    assert edited["quality"]["checked"] is True
    assert spans(edited, edited["glosses"]) == ["facticity", "colo"] and spans(edited, edited["readings"]) == ["will"]
    assert quality_repo.get_quality(app_client.app.state.pr.db, edited["id"]) is not None
    assert wait_rows(app_client, unit_id)["failed_count"] == 0


def test_role_and_notes_travel_with_every_version_sent(app_client, fake_client):
    """specs/004 T014: offsets are positions in the row's source text; old ambiguity annotations have none."""
    respond(fake_client, {"c1.1": {**chunk("c1.1", GOOD), "role_in_paragraph": "Opens the comparison.",
                                   "notes": [{"kind": "term_sense", "source_sentence": "s1.1", "source": "history",
                                              "text": "Where it came from.", "disputed": False, "ref_hint": ""}]}})
    unit_id, unit = render(app_client, SOURCE)
    row = unit["rows"][0]
    version = row["shown_version"]
    assert version["role_in_paragraph"] == "Opens the comparison."
    note, = version["notes"]
    assert row["source"]["text"][note["start"]:note["end"]] == "history"
    assert (note["kind"], note["ref"], note["sentence_id"]) == ("term_sense", None,
                                                                row["source"]["sentences"][0]["id"])
    single = app_client.get(f"/api/chunks/{row['chunk_id']}/versions/{version['id']}").json()
    assert (single["notes"], single["role_in_paragraph"]) == (version["notes"], version["role_in_paragraph"])
    state = app_client.app.state.pr
    quality_repo.insert_annotations(state.db, version["id"], [
        {"kind": "ambiguity", "source_sentence_id": note["sentence_id"], "sentence_index": 0, "r_start": 0,
         "r_end": 3, "gloss": "this can mean one thing or another"}], [version["sentences"][0]["id"]])
    again = app_client.get(f"/api/units/{unit_id}").json()["rows"][0]["shown_version"]
    assert [(n["kind"], n["start"]) for n in again["notes"]] == [("term_sense", note["start"]), ("ambiguity", None)]
