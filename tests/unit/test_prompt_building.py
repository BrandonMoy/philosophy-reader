"""Deterministic request building (research R9)."""

from philreader.db.repo import chunks as chunks_repo
from philreader.ingest.text_import import import_text
from philreader.render.cache import request_hash
from philreader.render.prompts import UnitContext, build_chunk_request, build_preread_request

MODEL = "claude-opus-5-5"
TEXT = ("Heading of the chapter\n\n"
        "That all knowledge begins with experience there can be no doubt. It begins with it.\n\n"
        "But it does not follow that all arises out of experience. That is a question.\n\n"
        "Short one.\n\n"
        "Another short one.\n\n"
        "The final paragraph has one sentence that is long enough to stand on its own here, "
        "with many many words in it so that it is not batched with the short ones before it at all, "
        "since it has more than forty words in total which is the threshold for batching short chunks.")

PREREAD = {"id": "pre1", "outline": [{"heading": "Opening", "summary": "Sets out the question.",
                                      "blocks": ["p1", "p2", "p3"]}]}


def setup(db, profile):
    res = import_text(db, profile, title="Demo", text=TEXT)
    uc = UnitContext.load(db, res.reading_unit_ids[0])
    return res.reading_unit_ids[0], uc


def test_preread_request_has_ids_and_settings(db, profile):
    _, uc = setup(db, profile)
    req = build_preread_request(profile, MODEL, uc, user_entries=[])
    assert req.purpose == "preread"
    assert req.prompt_id == "preread"
    assert req.system == profile.system_prompt("preread")
    text = req.messages[0]["content"][0]["text"]
    assert "[p1]" in text and "[p2]" in text
    assert "[s2.1] That all knowledge begins with experience there can be no doubt." in text
    assert "[s2.2] It begins with it." in text
    assert req.params["effort"] == profile.model.preread_effort
    assert req.params["max_tokens"] == profile.model.max_tokens_preread
    assert req.output_schema["required"] == ["outline", "glossary", "blocks"]
    assert req.input_hashes["reading_unit_text"] == uc.unit["text_sha256"]
    assert req.meta["kind"] == "preread"


def test_preread_lists_user_entries(db, profile):
    _, uc = setup(db, profile)
    entry = {"term": "Dasein", "rendered_as": "Dasein", "gloss": "being-there", "surface_forms": ["Dasein"],
             "version_id": "v1"}
    req = build_preread_request(profile, MODEL, uc, user_entries=[entry])
    text = req.messages[0]["content"][-1]["text"]
    assert "Dasein" in text and "being-there" in text
    assert req.input_hashes["glossary_entry_versions"] == ["v1"]


def test_chunk_request_structure(db, profile):
    unit_id, uc = setup(db, profile)
    chunks = chunks_repo.chunks_for_unit(db, unit_id)
    target = chunks[2]  # third block
    cr = build_chunk_request(profile, MODEL, uc, [target["id"]], PREREAD, glossary=[])
    req = cr.request
    assert req.purpose == "render"
    assert req.prompt_id == "render_philosophy"
    assert req.system == profile.system_prompt("render_philosophy") + "\n" + profile.system_prompt("render_output")
    assert req.input_hashes["instructions_version"] == profile.prompt("render_philosophy").version
    assert len(req.messages) == 1 and req.messages[0]["role"] == "user"
    block_a, block_b = req.messages[0]["content"]
    assert block_a["cache_control"] == {"type": "ephemeral"}
    assert "[s2.1] That all knowledge" in block_a["text"]  # whole chapter
    assert "[s6.1] The final paragraph" in block_a["text"]  # including later text
    assert "Sets out the question." in block_a["text"]  # outline
    assert "cache_control" not in block_b
    b = block_b["text"]
    # Two preceding blocks' source text.
    assert "Heading of the chapter" in b and "That all knowledge begins" in b
    assert "c3.1" in b and "[s3.1] But it does not follow" in b
    assert cr.contexts[0].label == "c3.1"
    assert req.meta == {"kind": "render", "chunks": ["c3.1"]}
    assert "preset" not in req.params and "hint" not in req.params and "variant" not in req.params
    assert req.input_hashes["preread_version"] == "pre1"


def test_block_a_identical_across_chunks(db, profile):
    unit_id, uc = setup(db, profile)
    chunks = chunks_repo.chunks_for_unit(db, unit_id)
    a = build_chunk_request(profile, MODEL, uc, [chunks[1]["id"]], PREREAD, glossary=[]).request
    b = build_chunk_request(profile, MODEL, uc, [chunks[5]["id"]], PREREAD, glossary=[]).request
    assert a.system == b.system
    assert a.messages[0]["content"][0] == b.messages[0]["content"][0]
    assert a.messages[0]["content"][1] != b.messages[0]["content"][1]


def test_deterministic(db, profile):
    unit_id, uc = setup(db, profile)
    cid = chunks_repo.chunks_for_unit(db, unit_id)[1]["id"]
    h1 = request_hash(build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[]).request)
    uc2 = UnitContext.load(db, unit_id)
    h2 = request_hash(build_chunk_request(profile, MODEL, uc2, [cid], PREREAD, glossary=[]).request)
    assert h1 == h2


def test_batched_short_chunks_in_one_request(db, profile):
    unit_id, uc = setup(db, profile)
    chunks = chunks_repo.chunks_for_unit(db, unit_id)
    batches = uc.plan_batches(profile, [c["id"] for c in chunks])
    labels = [[uc.chunk_label(cid) for cid in b] for b in batches]
    # The heading (5 words) and paragraphs 2-5 are short; paragraph 2/3 are under 40 words too.
    assert labels[-1] == ["c6.1"]
    assert sum(len(b) for b in batches) == len(chunks)
    multi = next(b for b in batches if len(b) > 1)
    cr = build_chunk_request(profile, MODEL, uc, multi, PREREAD, glossary=[])
    assert cr.request.meta["chunks"] == [uc.chunk_label(c) for c in multi]
    assert len(cr.contexts) == len(multi)
    for ctx in cr.contexts:
        assert ctx.label in cr.request.messages[0]["content"][1]["text"]


def test_preset_hint_variant_enter_request(db, profile):
    unit_id, uc = setup(db, profile)
    cid = chunks_repo.chunks_for_unit(db, unit_id)[1]["id"]
    base = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[]).request
    p = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[], preset="simpler").request
    h = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[], hint="Shorter please").request
    v = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[], variant=2).request
    assert p.params["preset"] == "simpler" and profile.preset("simpler").instruction in p.messages[0]["content"][1]["text"]
    assert h.params["hint"] == "Shorter please" and "<style_hint>" in h.messages[0]["content"][1]["text"]
    assert v.params["variant"] == 2
    hashes = {request_hash(x) for x in (base, p, h, v)}
    assert len(hashes) == 4
    # The system prompt never changes with presets or hints (prompt cache stays valid).
    assert base.system == p.system == h.system == v.system


def test_repair_request_appends_errors(db, profile):
    unit_id, uc = setup(db, profile)
    cid = chunks_repo.chunks_for_unit(db, unit_id)[1]["id"]
    first = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[])
    prior = {"chunks": [{"chunk": "c2.1", "sentences": [], "terms": []}]}
    rep = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[],
                              repair=(prior, ["c2.1: no rendered sentences"]))
    req = rep.request
    assert req.purpose == "render_repair"
    assert req.prompt_id == "render_repair"
    assert req.messages[0] == first.request.messages[0]
    assert req.messages[1]["role"] == "assistant"
    assert req.messages[2]["role"] == "user"
    assert "no rendered sentences" in req.messages[2]["content"][0]["text"]
    assert req.meta["attempt"] == 2 and req.meta["kind"] == "render_repair"


# --- effective text and the "do not silently correct" rule (specs/002-source-repair US5) ------------------

def test_the_owners_instructions_have_the_rules_the_app_needs(profile):
    system = profile.system_prompt("render_philosophy")
    assert "## Terms" in system and "## Alignment" in system
    assert "Never write the gloss into the sentence text" in system
    assert not (profile.root / "prompts" / "render.md").exists()


def test_render_prompts_require_every_reading_to_be_reported(profile):
    from philreader.render.prompts import output_system

    for prompt_id in ("render_philosophy", "render_sentence"):
        system = output_system(profile, prompt_id)
        assert "extraction damage" in system and '"readings"' in system
        assert "Never read damaged text without reporting it" in system
        assert "Do not silently correct" not in system
    # The owner's paragraph instructions move to version 3 of the output when they rewrite them (specs/004 T029).
    assert profile.prompt("render_philosophy").output_schema in ("rendering-output/2", "rendering-output/3")
    assert profile.prompt("render_sentence").output_schema == "rendering-output/3"


def test_the_output_fields_and_schema_carry_notes_and_the_role(profile):
    from philreader.render.prompts import load_schema, output_system

    chunk = load_schema("rendering-output")["properties"]["chunks"]["items"]
    assert "ambiguities" not in chunk["properties"]
    assert {"notes", "role_in_paragraph"} <= set(chunk["required"])
    system = output_system(profile, "render_philosophy")
    for word in ("role_in_paragraph", "term_sense", "scare_quotes", "etymology", "cross_reference", "ref_hint"):
        assert word in system
    assert 'an empty "role_in_paragraph"' in profile.system_prompt("render_sentence")


def test_feedback_request_carries_the_prior_output_and_the_problems(db, profile):
    unit_id, uc = setup(db, profile)
    cid = chunks_repo.chunks_for_unit(db, unit_id)[1]["id"]
    first = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[]).request
    prior = {"chunks": []}
    req = build_chunk_request(profile, MODEL, uc, [cid], PREREAD, glossary=[],
                              feedback=(prior, ["Too close to the source"])).request
    assert (req.purpose, req.prompt_id, req.meta["kind"]) == ("render_repair", "render_feedback", "render_feedback")
    assert req.messages[0] == first.messages[0]
    assert "Too close to the source" in req.messages[2]["content"][0]["text"]
    assert request_hash(req) != request_hash(first)


def test_request_uses_effective_text_and_its_hash_follows_it(db, profile):
    from philreader.db.repo import corrections as corr

    unit_id, uc = setup(db, profile)
    chunks = chunks_repo.chunks_for_unit(db, unit_id)
    target = chunks[2]
    before = build_chunk_request(profile, MODEL, uc, [target["id"]], PREREAD, glossary=[])
    again = build_chunk_request(profile, MODEL, UnitContext.load(db, unit_id), [target["id"]], PREREAD, glossary=[])
    assert request_hash(before.request) == request_hash(again.request)             # unchanged text, unchanged hash
    block = db.one("SELECT b.id, u.document_id, b.text FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id "
                   "WHERE b.id = ?", (target["block_id"],))
    sent = db.one("SELECT id FROM source_sentences WHERE block_id = ? ORDER BY seq LIMIT 1", (block["id"],))
    run = corr.insert_run(db, document_id=block["document_id"], pages=[0], estimate={}, confirmed_at="2026-12-13T00:00:00Z")
    corr.insert_correction(db, run_id=run, block_id=block["id"], sentence_id=sent["id"], orig_start=0, orig_end=3,
                           original=block["text"][:3], replacement="Yet", kind="misread", confidence="confident")
    after = build_chunk_request(profile, MODEL, UnitContext.load(db, unit_id), [target["id"]], PREREAD, glossary=[])
    assert "[s3.1] Yet it does not follow" in after.request.messages[0]["content"][0]["text"]
    assert request_hash(after.request) != request_hash(before.request)
