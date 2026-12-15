"""Section and book context for a run of focused sentences, and the contents pre-read (specs/004 R6, R7, R9).

One small structured call per run, through the model-call log. A stored layer is served without a call; a new
one is made only when asked for, and concurrent identical requests share one call."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from philreader.context import book_map
from philreader.db.connection import sha256_nfc
from philreader.db.repo import context as context_repo
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import units as units_repo
from philreader.glossary import service as glossary
from philreader.render.cache import execute, lookup, request_hash
from philreader.render.client import ModelError, ModelRequest
from philreader.render.cost import THINKING_ALLOWANCE, price_for, request_chars, token_ratio
from philreader.render.prompts import (UnitContext, block_a, glossary_lines, load_schema, model_params,
                                        outline_text)

PROMPTS = {"section": "context_section", "book": "context_book"}
SURVEY_PROMPT = "preread_contents"
MAX_SURVEY_CHARS = 6000
PLACEHOLDER_VERSION = "0.0.0"
MAX_CHARS = {"section": 3000, "book": 3000}
EXPECTED_OUTPUT_TOKENS = 250


class BadRun(Exception):
    """The sentences are not a run of one paragraph of this unit."""


class InstructionsMissing(Exception):
    pass


class BookMaterialMissing(Exception):
    def __init__(self, details: dict[str, Any]):
        self.details = details
        super().__init__("not enough of the book has been read")


@dataclass
class Run:
    first_id: str
    last_id: str
    block: dict[str, Any]
    sentences: list[dict[str, Any]]
    text: str

    @property
    def sha(self) -> str:
        return sha256_nfc(self.text)


def run_of(uc: UnitContext, first_id: str, last_id: str) -> Run:
    for block in uc.blocks:
        sentences = uc.sentences[block["id"]]
        at = {s["id"]: i for i, s in enumerate(sentences)}
        if first_id in at and last_id in at and at[first_id] <= at[last_id]:
            chosen = sentences[at[first_id]:at[last_id] + 1]
            return Run(first_id, last_id, block, chosen, " ".join(uc.sentence_text(block, s) for s in chosen))
    raise BadRun()


def preread_of(state, unit_id: str) -> dict[str, Any] | None:
    return (renderings_repo.latest_preread(state.db, unit_id, status="ready")
            or renderings_repo.latest_preread(state.db, unit_id))


def require_instructions(state, prompt_id: str) -> None:
    if state.profile().prompt(prompt_id).version == PLACEHOLDER_VERSION:
        raise InstructionsMissing(prompt_id)


def model_of(state) -> str:
    return state.resolver().current() or state.profile().model.family


def small_request(state, model: str, purpose: str, prompt_id: str, content: list[dict[str, Any]],
                  input_hashes: dict[str, Any], meta: dict[str, Any]) -> ModelRequest:
    profile = state.profile()
    return ModelRequest(
        purpose=purpose, model_family=profile.model.family if not profile.model.pin else "pinned",
        model_resolved=model, prompt_id=prompt_id, prompt_version=profile.prompt(prompt_id).version,
        profile_id=profile.id, profile_version=profile.version,
        params=model_params(profile, profile.model.context_effort, profile.model.max_tokens_context),
        system=profile.system_prompt(prompt_id), messages=[{"role": "user", "content": content}],
        output_schema=load_schema("context-output"), input_hashes=input_hashes, meta=meta)


def focused_block(uc: UnitContext, run: Run) -> str:
    return (f"<focused_sentences paragraph=\"{uc.block_tag(run.block)}\">\n"
            f"{uc.labelled_block(run.block, run.sentences)}\n</focused_sentences>")


def section_request(state, uc: UnitContext, run: Run, model: str) -> ModelRequest:
    preread = preread_of(state, uc.unit["id"])
    entries = glossary.relevant_entries(state.db, uc.unit["document_id"], [uc.block_text(run.block)])
    parts = [f"<glossary>\n{glossary_lines(entries)}\n</glossary>"] if entries else []
    parts += [focused_block(uc, run), "Explain the focused sentences in the context of this section now."]
    return small_request(
        state, model, "background", "context_section",
        [block_a(uc, preread), {"type": "text", "text": "\n\n".join(parts)}],
        {"reading_unit_text": uc.unit["text_sha256"], "run_text": run.sha,
         "preread_version": (preread or {}).get("id"),
         "glossary_entry_versions": [e["version_id"] for e in entries]},
        {"kind": "context_section"})


def book_request(state, uc: UnitContext, run: Run, book: dict[str, Any], model: str) -> ModelRequest:
    document_id = uc.unit["document_id"]
    preread = preread_of(state, uc.unit["id"])
    wide = [f"<table_of_contents>\n{book_map.contents_lines(state.db, document_id, headings=False)}\n"
            f"</table_of_contents>"]
    if book["contents_survey"]:
        wide.append(f"<contents_survey>\n{book['contents_survey']}\n</contents_survey>")
    wide.append(f"<outlines_of_units_read>\n{book['text'] or '(none yet)'}\n</outlines_of_units_read>")
    near = [f"<current_unit title=\"{uc.unit['title']}\">\n<outline>\n{outline_text(preread)}\n</outline>\n"
            f"</current_unit>", focused_block(uc, run),
            "Explain the focused sentences in the context of the whole book now."]
    return small_request(
        state, model, "background", "context_book",
        [{"type": "text", "text": "\n\n".join(wide), "cache_control": {"type": "ephemeral"}},
         {"type": "text", "text": "\n\n".join(near)}],
        {"book_map_version": book["version"], "run_text": run.sha, "preread_version": (preread or {}).get("id")},
        {"kind": "context_book"})


def build(state, uc: UnitContext, level: str, run: Run) -> tuple[ModelRequest, dict[str, Any]]:
    """The request for one level, and what to record with its answer."""
    if level == "book":
        document_id = uc.unit["document_id"]
        book = book_map.refresh(state.db, document_id)  # brings books pre-read before spec 004 up to date
        found = book_map.material(state.db, document_id)
        if not found.pop("available") or book is None:
            raise BookMaterialMissing(found)
        require_instructions(state, PROMPTS[level])
        return (book_request(state, uc, run, book, model_of(state)),
                {"drawn_unit_ids": book["built_from_unit_ids"], "book_map_id": book["id"]})
    require_instructions(state, PROMPTS[level])
    return section_request(state, uc, run, model_of(state)), {"drawn_unit_ids": [uc.unit["id"]]}


def estimate_request(state, req: ModelRequest) -> dict[str, float]:
    """Cost range of one small call. A request already answered costs nothing."""
    if lookup(state.db, request_hash(req)) is not None:
        return {"est_usd_low": 0.0, "est_usd_high": 0.0}
    price = price_for(state.pricing, req.model_resolved)
    tokens = request_chars(req) / token_ratio(state.db)
    thinking = THINKING_ALLOWANCE.get(req.params.get("effort"), 600)
    base = tokens * price["input"]
    low = base + EXPECTED_OUTPUT_TOKENS * price["output"]
    high = tokens * price.get("cache_write_5m", price["input"]) + (EXPECTED_OUTPUT_TOKENS + thinking) * price["output"]
    return {"est_usd_low": round(low / 1_000_000, 6), "est_usd_high": round(high / 1_000_000, 6)}


# --- stored layers --------------------------------------------------------------------------------

def stored(state, level: str, run: Run) -> dict[str, Any] | None:
    return context_repo.latest_layer(state.db, level, run.first_id, run.last_id)


def layer_payload(state, uc: UnitContext, layer: dict[str, Any]) -> dict[str, Any]:
    try:
        current = run_of(uc, layer["first_source_sentence_id"], layer["last_source_sentence_id"]).sha
    except BadRun:
        current = None
    units = []
    for unit_id in layer["drawn_unit_ids"]:
        unit = units_repo.get_unit(state.db, unit_id)
        if unit is not None:
            units.append({"id": unit_id, "title": unit["title"]})
    return {"id": layer["id"], "level": layer["level"], "text": layer["text"],
            "first_sentence_id": layer["first_source_sentence_id"],
            "last_sentence_id": layer["last_source_sentence_id"], "drawn_units": units,
            "earlier_text": current != layer["source_text_sha256"]}


def _valid(limit: int):
    def validate(data: Any) -> list[str]:
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str) or not text.strip():
            return ["the answer is empty"]
        if len(text) > limit:
            return [f"the answer is longer than {limit} characters"]
        return []
    return validate


async def generate(state, uc: UnitContext, level: str, run: Run, *, regenerate: bool = False) \
        -> tuple[dict[str, Any], float]:
    """A new layer and what it cost. Requests identical to one in flight wait for it."""
    req, record = build(state, uc, level, run)
    if state.resolver().current() is None:
        raise ModelError("offline")
    inflight: dict[str, asyncio.Task] = state.services.setdefault("context_inflight", {})
    key = request_hash(req)
    task = inflight.get(key)
    if task is None:
        async def call() -> tuple[dict[str, Any], float]:
            out = await execute(state.db, state.client, req, pricing=state.pricing, validate=_valid(MAX_CHARS[level]),
                                use_cache=not regenerate)
            layer = context_repo.insert_layer(
                state.db, reading_unit_id=uc.unit["id"], first_source_sentence_id=run.first_id,
                last_source_sentence_id=run.last_id, level=level, text=out.data["text"].strip(),
                model=out.model_served or req.model_resolved, prompt_version=req.prompt_version, input_hash=key,
                source_text_sha256=run.sha, provenance_call_id=out.call_id, **record)
            return layer, out.cost_usd

        task = inflight[key] = asyncio.ensure_future(call())
        task.add_done_callback(lambda _: inflight.pop(key, None))
    return await asyncio.shield(task)


# --- the contents pre-read ------------------------------------------------------------------------

def survey_request(state, document_id: str) -> ModelRequest:
    require_instructions(state, SURVEY_PROMPT)
    title = docs_repo.get_document(state.db, document_id)["title"]
    text = (f"Book: {title}\n\n<contents>\n{book_map.contents_lines(state.db, document_id, headings=True)}\n"
            f"</contents>\n\nDescribe what these titles and headings show about the book now.")
    return small_request(state, model_of(state), "preread", SURVEY_PROMPT, [{"type": "text", "text": text}],
                         {"contents": sha256_nfc(text)}, {"kind": "preread_contents"})


async def survey(state, document_id: str) -> int:
    """Read the titles and headings, and keep the result on a new version of the book map."""
    req = survey_request(state, document_id)
    if state.resolver().current() is None:
        raise ModelError("offline")
    out = await execute(state.db, state.client, req, pricing=state.pricing, validate=_valid(MAX_SURVEY_CHARS))
    return book_map.refresh(state.db, document_id, contents_survey=out.data["text"].strip(),
                            survey_call_id=out.call_id)["version"]
