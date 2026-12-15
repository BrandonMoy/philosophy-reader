"""The section request and layer storage (specs/004 research R6, R7)."""

import asyncio

from philreader.context import service
from philreader.render.prompts import UnitContext
from tests.integration.test_quality_retry import GOOD, SOURCE, chunk, render, respond


def setup(app_client, fake_client):
    fake_client.responders.insert(0, lambda req: {"text": "Where this sits."}
                                  if req.meta.get("kind") == "context_section" else None)
    respond(fake_client, {"c1.1": chunk("c1.1", GOOD)})
    unit_id, unit = render(app_client, SOURCE)
    state = app_client.app.state.pr
    uc = UnitContext.load(state.db, unit_id)
    sid = unit["rows"][0]["source"]["sentences"][0]["id"]
    return state, uc, service.run_of(uc, sid, sid)


def calls(state, fake_client):
    return [r for r in fake_client.requests if r.meta.get("kind") == "context_section"]


def test_the_request_holds_the_chapter_outline_and_focused_sentences(app_client, fake_client):
    state, uc, run = setup(app_client, fake_client)
    req, record = service.build(state, uc, "section", run)
    chapter, rest = (part["text"] for part in req.messages[0]["content"])
    assert "<chapter>" in chapter and "<outline>" in chapter
    assert "<focused_sentences" in rest and SOURCE in rest
    assert (req.purpose, req.prompt_id, req.params["effort"]) == ("background", "context_section", "low")
    assert req.output_schema["required"] == ["text"]
    assert record == {"drawn_unit_ids": [uc.unit["id"]]}


def test_identical_concurrent_requests_make_one_call(app_client, fake_client):
    state, uc, run = setup(app_client, fake_client)

    async def both():
        return await asyncio.gather(service.generate(state, uc, "section", run),
                                    service.generate(state, uc, "section", run))

    (first, _), (second, _) = asyncio.run(both())
    assert first["id"] == second["id"] and len(calls(state, fake_client)) == 1
    assert service.stored(state, "section", run)["id"] == first["id"]
    row = state.db.one("SELECT purpose, prompt_id FROM model_calls WHERE id = ?", (first["provenance_call_id"],))
    assert tuple(row) == ("background", "context_section")


def test_regenerate_adds_a_row_and_changed_text_is_marked(app_client, fake_client):
    state, uc, run = setup(app_client, fake_client)
    first, _ = asyncio.run(service.generate(state, uc, "section", run))
    second, _ = asyncio.run(service.generate(state, uc, "section", run, regenerate=True))
    assert first["id"] != second["id"] and len(calls(state, fake_client)) == 2
    assert service.layer_payload(state, uc, second)["earlier_text"] is False
    assert service.layer_payload(state, uc, {**second, "source_text_sha256": "other"})["earlier_text"] is True
