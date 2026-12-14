"""Renderings are made from the effective text and become stale exactly when it changes
(specs/002-source-repair US5, FR-014..FR-017a, SC-007)."""

from philreader.db.connection import sha256_nfc
from philreader.db.repo import corrections as corr
from philreader.render.alignment import validate_rendering
from philreader.render.prompts import UnitContext
from philreader.repair.effective import effective_chunk_text
import re

from tests.integration.helpers import render_and_wait
from tests.integration.repair_helpers import CASES, case_responder, import_cases_text, run_repair


def request_text(req) -> str:
    parts = []
    for m in req.messages:
        c = m["content"]
        parts.extend([c] if isinstance(c, str) else [b.get("text", "") for b in c])
    return "\n".join(parts)


def render_responder(req):
    """Answers pre-read and render requests from what the request itself contains."""
    kind = req.meta.get("kind")
    text = request_text(req)
    if kind == "preread":
        blocks = sorted(set(re.findall(r"\[(p\d+)\]", text)))
        return {"outline": [{"heading": "h", "summary": "s", "blocks": blocks}], "glossary": [],
                "blocks": [{"block": b, "role_note": "Claim", "background_topic": None} for b in blocks]}
    if kind in ("render", "render_repair"):
        target = text.split("<target_chunks>")[-1].split("</target_chunks>")[0]
        chunks = []
        for m in re.finditer(r"(c\d+\.\d+) \(paragraph[^)]*\):\n(.*?)(?=\n\nc\d+\.\d+ \(|$)", target, re.S):
            ids = re.findall(r"\[(s\d+\.\d+)\]", m.group(2))
            chunks.append({"chunk": m.group(1), "sentences": [{"id": "r1", "text": "Restated.", "covers": ids}], "terms": []})
        return {"chunks": chunks}
    return None



def repaired_and_rendered(app_client, app, fake_client, case="mixed"):
    doc_id = import_cases_text(app_client)
    fake_client.responders.insert(0, case_responder(case))
    fake_client.responders.append(render_responder)
    run_repair(app_client, doc_id)
    unit_id = app_client.get(f"/api/documents/{doc_id}").json()["units"][0]["id"]
    fake_client.requests.clear()
    unit = render_and_wait(app_client, unit_id)
    return doc_id, unit_id, unit


def block_of(app, doc_id):
    return app.state.pr.db.one(
        "SELECT b.id FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?", (doc_id,))["id"]


def span_for(app, block_id, original):
    return next(s for s in corr.span_states(app.state.pr.db, block_id) if s.correction["original"] == original)


def decide(app, block_id, span, decision, replacement=None):
    corr.insert_decision(app.state.pr.db, block_id=block_id, orig_start=span.orig_start, orig_end=span.orig_end,
                         decision=decision, replacement=replacement)


def test_request_text_is_the_effective_text_and_the_hash_is_recorded(app_client, app, fake_client):
    doc_id, unit_id, unit = repaired_and_rendered(app_client, app, fake_client)
    sent = " ".join(request_text(r) for r in fake_client.requests if r.purpose == "render")
    assert "The will of the people" in sent and "human being" in sent
    assert "The wiH of the people" not in sent
    assert "~~s?tution" in sent                                  # an uncertain span stays verbatim (SC-007)
    db = app.state.pr.db
    for row in unit["rows"]:
        v = db.one("SELECT source_text_sha256 FROM rendering_versions WHERE id = ?", (row["shown_version"]["id"],))
        assert v["source_text_sha256"] == sha256_nfc(effective_chunk_text(db, row["chunk_id"]))
        assert row["stale"] is False


def test_uncertain_span_renders_and_carries_the_flag(app_client, app, fake_client):
    _, unit_id, unit = repaired_and_rendered(app_client, app, fake_client)
    flagged = [r for r in unit["rows"] if r["covers_uncertain"]]
    assert flagged and flagged[0]["covers_uncertain"][0]["original"] == "~~s?tution"
    assert unit["stale_count"] == 0


def test_reject_stales_only_covering_renderings_and_accept_stales_none(app_client, app, fake_client):
    doc_id, unit_id, _ = repaired_and_rendered(app_client, app, fake_client)
    block_id = block_of(app, doc_id)
    decide(app, block_id, span_for(app, block_id, "wiH"), "accept")
    assert app_client.get(f"/api/units/{unit_id}").json()["stale_count"] == 0
    decide(app, block_id, span_for(app, block_id, "hurnan"), "reject")
    after = app_client.get(f"/api/units/{unit_id}").json()
    assert after["stale_count"] >= 1 and any(r["stale"] for r in after["rows"])


def test_leave_clears_the_flag_without_staling_but_an_edit_stales(app_client, app, fake_client):
    doc_id, unit_id, _ = repaired_and_rendered(app_client, app, fake_client)
    block_id = block_of(app, doc_id)
    decide(app, block_id, span_for(app, block_id, "~~s?tution"), "leave")
    data = app_client.get(f"/api/units/{unit_id}").json()
    assert data["stale_count"] == 0 and all(not r["covers_uncertain"] for r in data["rows"])


def test_resolving_an_uncertain_span_with_text_stales_the_rendering(app_client, app, fake_client):
    doc_id, unit_id, _ = repaired_and_rendered(app_client, app, fake_client)
    block_id = block_of(app, doc_id)
    decide(app, block_id, span_for(app, block_id, "~~s?tution"), "edit", replacement="substitution")
    data = app_client.get(f"/api/units/{unit_id}").json()
    assert data["stale_count"] >= 1


def test_a_rendering_without_a_recorded_hash_is_compared_with_the_original_chunk(app_client, app, fake_client):
    doc = app_client.post("/api/documents/text", json={"title": "Old", "text": "A plain first sentence. And a second one."}).json()
    unit_id = doc["reading_unit_id"]
    unit = render_and_wait(app_client, unit_id)
    db = app.state.pr.db
    with db.tx() as conn:
        conn.execute("UPDATE rendering_versions SET source_text_sha256 = NULL")
    data = app_client.get(f"/api/units/{unit_id}").json()
    assert data["stale_count"] == 0 and all(r["stale"] is False for r in data["rows"])


def test_term_quotes_from_corrected_text_pass_alignment_and_store_original_offsets(app_client, app, fake_client):
    """The model quotes the text it was sent (corrected); stored offsets stay in the original's coordinates."""
    doc_id, unit_id, _ = repaired_and_rendered(app_client, app, fake_client)
    db = app.state.pr.db
    uc = UnitContext.load(db, unit_id)
    original = db.one("SELECT text FROM blocks WHERE id = ?", (block_of(app, doc_id),))["text"]
    block = uc.blocks[0]
    sent = next(s for s in uc.sentences[block["id"]] if "human being" in uc.sentence_text(block, s))
    ctx = next(uc.context(ch["id"]) for ch in uc.chunks
               if any(s["id"] == sent["id"] for s in uc.chunk_sentences(ch["id"])))
    ref = next(s for s in ctx.sentences if s.id == sent["id"])
    glossary = {"g1": {"entry_id": "e", "version_id": "v", "origin": "user", "term": "human", "rendered_as": "person",
                       "surface_forms": ["human"]}}
    output = {"sentences": [{"id": "r1", "text": "A person.", "covers": [s.label for s in ctx.sentences]}],
              "terms": [{"entry": "g1", "rendered_sentence": "r1", "rendered": "person",
                         "source_sentence": ref.label, "source": "human"}]}
    result = validate_rendering(ctx, glossary, output)
    assert result.ok, result.errors
    term = result.terms[0]
    assert original[term["s_start"]:term["s_end"]] == "hurnan"       # the corrected word's place in the original
