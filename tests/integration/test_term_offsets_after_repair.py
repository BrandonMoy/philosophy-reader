"""Term highlights and graders work from the corrected text (specs/002-source-repair FR-014)."""

from pathlib import Path

from philreader.evaluation.runner import EvalContext, grading_item
from philreader.render.chunk_render import relative_detail
from philreader.render.prompts import UnitContext
from philreader.db.repo import renderings as renderings_repo

from tests.integration.helpers import render_and_wait
from tests.integration.repair_helpers import case_responder, import_cases_text, run_repair
from tests.integration.test_render_from_effective import render_responder, request_text


def term_responder(req):
    """Like render_responder, but records a term quoted from the corrected word 'human'."""
    out = render_responder(req)
    if req.meta.get("kind") not in ("render", "render_repair"):
        return out
    target = request_text(req).split("<target_chunks>")[-1]
    for chunk in out["chunks"]:
        ids = chunk["sentences"][0]["covers"]
        for sid in ids:
            sentence = target.split(f"[{sid}] ")[-1].split("[s")[0]
            if "human being" in sentence:
                chunk["sentences"][0]["text"] = "A person."
                chunk["terms"] = [{"entry": "g1", "rendered_sentence": "r1", "rendered": "person",
                                   "source_sentence": sid, "source": "human"}]
    return out


def rendered_with_term(app_client, fake_client):
    doc_id = import_cases_text(app_client)
    fake_client.responders.insert(0, case_responder("mixed"))
    fake_client.responders.append(term_responder)
    run_repair(app_client, doc_id)
    r = app_client.post(f"/api/documents/{doc_id}/glossary",
                        json={"term": "human", "gloss": "g", "rendered_as": "person", "surface_forms": ["human"]})
    entry_id = r.json()["entry_id"]
    unit_id = app_client.get(f"/api/documents/{doc_id}").json()["units"][0]["id"]
    unit = render_and_wait(app_client, unit_id)
    row = next(r for r in unit["rows"] if r["shown_version"] and r["shown_version"]["terms"])
    return unit_id, row, entry_id


def check(row, term):
    assert row["source"]["text"][term["s_start"]:term["s_end"]] == "human"
    assert row["source"]["original_text"][term["orig_s_start"]:term["orig_s_end"]] == "hurnan"


def test_every_endpoint_places_the_term_on_the_corrected_word(app_client, app, fake_client):
    unit_id, row, entry_id = rendered_with_term(app_client, fake_client)
    check(row, row["shown_version"]["terms"][0])

    version_id = row["shown_version"]["id"]
    older = app_client.get(f"/api/chunks/{row['chunk_id']}/versions/{version_id}").json()
    check(row, older["terms"][0])

    db = app.state.pr.db
    live = relative_detail(app.state.pr, UnitContext.load(db, unit_id), row["chunk_id"], renderings_repo.version_detail(db, version_id))
    check(row, live["terms"][0])

    detail = app_client.get(f"/api/glossary/{entry_id}").json()
    check(row, detail["occurrences"][0])
    assert detail["source_matches"], "the source scan must find the corrected word"


def test_graders_receive_the_text_the_renderer_saw(app_client, app, fake_client):
    unit_id, row, _ = rendered_with_term(app_client, fake_client)
    ctx = EvalContext(state=app.state.pr, config={}, eval_dir=Path("."), judges=[])
    item = grading_item(ctx, "x", unit_id, [row["chunk_id"]])
    source = " ".join(s["text"] for s in item["source"])
    assert "human being" in source and "hurnan" not in source
