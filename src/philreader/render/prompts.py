"""Deterministic request building for the two passes (research R9).

Prefix order, most stable first: system (filled profile prompt, identical for every request of a
profile version) -> user block A (whole chapter with ids + outline; explicit cache breakpoint) ->
user block B (volatile: relevant glossary entries, two preceding paragraphs, target chunks,
style request).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from philreader.db.connection import Database, sha256_nfc
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import units as units_repo
from philreader.render.alignment import ChunkContext, SourceSentenceRef
from philreader.render.client import ModelRequest
from philreader.render.profiles import Profile, fill_placeholders, hint_block
from philreader.segment.chunking import ChunkingConfig, plan_batches, word_count

SCHEMA_DIR = Path(__file__).parent / "schemas"
INSTRUCTIONS = "render_philosophy"   # the owner's paragraph instructions (specs/003 plan "render_philosophy.md")
OUTPUT_CONTRACT = "render_output"    # which output fields to fill; appended after the instructions, no style rules
FEEDBACK = "render_feedback"         # the one retry after failed checks


@lru_cache(maxsize=None)
def load_schema(name: str) -> dict[str, Any]:
    data = json.loads((SCHEMA_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if k not in ("$schema", "$id")}


def chunk_label(block_seq: int, chunk_seq: int) -> str:
    return f"c{block_seq + 1}.{chunk_seq + 1}"


@dataclass
class UnitContext:
    unit: dict[str, Any]
    blocks: list[dict[str, Any]]
    sentences: dict[str, list[dict[str, Any]]]  # block_id -> sentences
    chunks: list[dict[str, Any]]
    _by_chunk: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _by_block: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    db: Any = field(default=None, repr=False)
    _eff: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, db: Database, unit_id: str) -> "UnitContext":
        unit = units_repo.get_unit(db, unit_id)
        if unit is None:
            raise KeyError(unit_id)
        blocks = [dict(b) for b in units_repo.blocks_for_unit(db, unit_id)]
        sentences: dict[str, list[dict[str, Any]]] = {b["id"]: [] for b in blocks}
        for s in units_repo.sentences_for_unit(db, unit_id):
            sentences[s["block_id"]].append(dict(s))
        chunks = [dict(c) for c in chunks_repo.chunks_for_unit(db, unit_id)]
        ctx = cls(dict(unit), blocks, sentences, chunks, db=db)
        ctx._by_chunk = {c["id"]: c for c in chunks}
        ctx._by_block = {b["id"]: b for b in blocks}
        return ctx

    # --- labels and text ---------------------------------------------------------------------
    def chunk(self, chunk_id: str) -> dict[str, Any]:
        return self._by_chunk[chunk_id]

    def block(self, block_id: str) -> dict[str, Any]:
        return self._by_block[block_id]

    def chunk_label(self, chunk_id: str) -> str:
        c = self._by_chunk[chunk_id]
        return chunk_label(c["block_seq"], c["seq"])

    def chunk_by_label(self, label: str) -> dict[str, Any]:
        for c in self.chunks:
            if chunk_label(c["block_seq"], c["seq"]) == label:
                return c
        raise KeyError(label)

    def chunk_sentences(self, chunk_id: str) -> list[dict[str, Any]]:
        c = self._by_chunk[chunk_id]
        return [s for s in self.sentences[c["block_id"]]
                if c["first_sentence_seq"] <= s["seq"] <= c["last_sentence_seq"]]

    def chunk_span(self, chunk_id: str) -> tuple[int, int]:
        ss = self.chunk_sentences(chunk_id)
        return ss[0]["start"], ss[-1]["end"]

    # Requests are built from the effective text: the original plus the corrections in force (FR-014).
    # Alignment checks quotes against that same text; stored term offsets stay in original coordinates.
    def _effective(self, block_id: str):
        if block_id not in self._eff:
            from philreader.repair.effective import effective_block
            self._eff[block_id] = effective_block(self.db, block_id)
        return self._eff[block_id]

    def block_text(self, block: dict[str, Any]) -> str:
        return self._effective(block["id"]).text if self.db is not None else block["text"]

    def block_text_sha(self, block: dict[str, Any]) -> str:
        return sha256_nfc(self.block_text(block)) if self.db is not None else block["text_sha256"]

    def sentence_text(self, block: dict[str, Any], s: dict[str, Any]) -> str:
        if self.db is None:
            return block["text"][s["start"]:s["end"]]
        from philreader.repair.effective import effective_span
        eb = self._effective(block["id"])
        a, e = effective_span(eb, s["start"], s["end"])
        return eb.text[a:e]

    def chunk_text(self, chunk_id: str) -> str:
        c = self._by_chunk[chunk_id]
        block = self._by_block[c["block_id"]]
        ss = self.chunk_sentences(chunk_id)
        if self.db is None:
            return c["block_text"][ss[0]["start"]:ss[-1]["end"]]
        from philreader.repair.effective import effective_span
        eb = self._effective(block["id"])
        return eb.text[effective_span(eb, ss[0]["start"], ss[0]["end"])[0]:effective_span(eb, ss[-1]["start"], ss[-1]["end"])[1]]

    def chunk_text_sha(self, chunk_id: str) -> str:
        return sha256_nfc(self.chunk_text(chunk_id))

    def italics(self, block: dict[str, Any]) -> list[str]:
        """Italic phrases the extractor recorded for the block (none for pasted text and older extractions)."""
        if self.db is None:
            return []
        row = self.db.one("""SELECT e.italics FROM blocks b JOIN extracted_blocks e ON e.id = b.extracted_block_id
                             WHERE b.id = ?""", (block["id"],))
        return json.loads(row["italics"]) if row else []

    def block_chunks(self, block_id: str) -> list[dict[str, Any]]:
        return [c for c in self.chunks if c["block_id"] == block_id]

    def labelled_block(self, block: dict[str, Any], sentences: list[dict[str, Any]] | None = None) -> str:
        ss = sentences if sentences is not None else self.sentences[block["id"]]
        return " ".join(f"[{s['label']}] {self.sentence_text(block, s)}" for s in ss)

    def block_tag(self, block: dict[str, Any]) -> str:
        tag = f"p{block['seq'] + 1}"
        return tag if block["kind"] == "paragraph" else f"{tag} {block['kind']}"

    def chapter_text(self) -> str:
        return "\n\n".join(f"[{self.block_tag(b)}] {self.labelled_block(b)}" for b in self.blocks)

    def context(self, chunk_id: str) -> ChunkContext:
        c = self._by_chunk[chunk_id]
        block = self._by_block[c["block_id"]]
        text, offset_map, spans = block["text"], None, [(s["start"], s["end"]) for s in self.chunk_sentences(chunk_id)]
        if self.db is not None:
            from philreader.repair.effective import effective_span
            eb = self._effective(block["id"])
            text, offset_map = eb.text, eb.offset_map
            spans = [effective_span(eb, a, b) for a, b in spans]
        refs = [SourceSentenceRef(s["id"], s["label"], a, b)
                for s, (a, b) in zip(self.chunk_sentences(chunk_id), spans)]
        preceding = self.preceding_blocks(chunk_id, 2)
        surrounding = "\n\n".join([self.block_text(b) for b in preceding] + [self.block_text(block)])
        return ChunkContext(chunk_id=chunk_id, label=self.chunk_label(chunk_id), block_text=text,
                            sentences=refs, surrounding_text=surrounding, offset_map=offset_map)

    def preceding_blocks(self, chunk_id: str, n: int) -> list[dict[str, Any]]:
        c = self._by_chunk[chunk_id]
        idx = next(i for i, b in enumerate(self.blocks) if b["id"] == c["block_id"])
        return self.blocks[max(0, idx - n):idx]

    def plan_batches(self, profile: Profile, chunk_ids: list[str]) -> list[list[str]]:
        """Neighbouring short chunks go in one request (they stay separate chunks)."""
        cfg = ChunkingConfig.from_profile(profile.chunking)
        order = {c["id"]: i for i, c in enumerate(self.chunks)}
        ids = sorted(chunk_ids, key=lambda cid: order[cid])
        batches: list[list[str]] = []
        run: list[str] = []
        for cid in ids:  # only adjacent chunks may share a request
            if run and order[cid] != order[run[-1]] + 1:
                batches.extend(_batch(run, self, cfg))
                run = []
            run.append(cid)
        if run:
            batches.extend(_batch(run, self, cfg))
        return batches


def _batch(run: list[str], uc: UnitContext, cfg: ChunkingConfig) -> list[list[str]]:
    words = [word_count(uc.chunk_text(cid)) for cid in run]
    return [[run[i] for i in group] for group in plan_batches(words, cfg)]


def model_params(profile: Profile, effort: str, max_tokens: int, **extra: Any) -> dict[str, Any]:
    params = {"effort": effort, "max_tokens": max_tokens, "fallbacks": profile.model.fallbacks}
    params.update({k: v for k, v in extra.items() if v not in (None, "")})
    return params


def _base(profile: Profile, purpose: str, prompt_id: str, model: str, params: dict[str, Any], system: str,
          messages: list[dict[str, Any]], schema: str | None, input_hashes: dict[str, Any],
          meta: dict[str, Any], prompt_version_from: str | None = None) -> ModelRequest:
    prompt = profile.prompt(prompt_version_from or prompt_id)
    return ModelRequest(
        purpose=purpose, model_family=profile.model.family if not profile.model.pin else "pinned",
        model_resolved=model, prompt_id=prompt_id, prompt_version=prompt.version, profile_id=profile.id,
        profile_version=profile.version, params=params, system=system, messages=messages,
        output_schema=load_schema(schema) if schema else None, input_hashes=input_hashes, meta=meta)


# --- pass 1: pre-read ----------------------------------------------------------------------------

def glossary_lines(entries: list[dict[str, Any]], labels: bool = False) -> str:
    lines = []
    for n, e in enumerate(entries, start=1):
        forms = ", ".join(e.get("surface_forms") or [e["term"]])
        prefix = f"g{n}. " if labels else "- "
        line = (f"{prefix}{e['term']} — rendered as \"{e['rendered_as']}\"; gloss: {e['gloss']}; "
                f"source spellings: {forms}")
        if e.get("kind") == "special_sense":
            line += "; marked: special sense"
        elif e.get("kind") == "foreign":
            line += "; marked: foreign word"
        if e.get("confusable_with"):
            line += "; must not be replaced by: " + ", ".join(e["confusable_with"])
        lines.append(line)
    return "\n".join(lines)


def build_preread_request(profile: Profile, model: str, uc: UnitContext,
                          user_entries: list[dict[str, Any]]) -> ModelRequest:
    entries = sorted(user_entries, key=lambda e: e["term"].casefold())
    chapter = f"Title: {uc.unit['title']}\n\n<chapter>\n{uc.chapter_text()}\n</chapter>"
    if entries:
        edited = ("Glossary entries already edited by the reader (do not propose these terms again):\n"
                  + glossary_lines(entries))
    else:
        edited = "No glossary entries have been edited by the reader."
    messages = [{"role": "user", "content": [{"type": "text", "text": chapter}, {"type": "text", "text": edited}]}]
    return _base(
        profile, "preread", "preread", model,
        model_params(profile, profile.model.preread_effort, profile.model.max_tokens_preread),
        profile.system_prompt("preread"), messages, "preread-output",
        {"reading_unit_text": uc.unit["text_sha256"],
         "glossary_entry_versions": [e["version_id"] for e in entries]},
        {"kind": "preread"})


# --- pass 2: chunk rendering ---------------------------------------------------------------------

@dataclass
class ChunkRequest:
    request: ModelRequest
    contexts: list[ChunkContext]
    glossary: dict[str, dict[str, Any]]  # g-label -> entry
    chunk_ids: list[str]


def outline_text(preread: dict[str, Any] | None) -> str:
    if not preread or not preread.get("outline"):
        return "(no outline)"
    lines = []
    for item in preread["outline"]:
        blocks = ", ".join(item.get("blocks", []))
        lines.append(f"- {item.get('heading', '')} [{blocks}]: {item.get('summary', '')}")
    return "\n".join(lines)


def block_a(uc: UnitContext, preread: dict[str, Any] | None) -> dict[str, Any]:
    text = (f"Title: {uc.unit['title']}\n\n<chapter>\n{uc.chapter_text()}\n</chapter>\n\n"
            f"<outline>\n{outline_text(preread)}\n</outline>")
    return {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}


def target_text(uc: UnitContext, chunk_ids: list[str]) -> str:
    parts = []
    for cid in chunk_ids:
        c = uc.chunk(cid)
        block = uc.block(c["block_id"])
        siblings = uc.block_chunks(c["block_id"])
        where = f"paragraph {uc.block_tag(block)}"
        if len(siblings) > 1:
            where += f", part {c['seq'] + 1} of {len(siblings)}"
        parts.append(f"{uc.chunk_label(cid)} ({where}):\n{uc.labelled_block(block, uc.chunk_sentences(cid))}")
    return "\n\n".join(parts)


def candidate_lines(uc: UnitContext, chunk_ids: list[str], entries: list[dict[str, Any]]) -> list[str]:
    """Foreign-word candidates per target chunk, as the gloss check will see them."""
    from philreader.checks.foreign import candidates

    lines = []
    for cid in chunk_ids:
        block = uc.block(uc.chunk(cid)["block_id"])
        sentences = [(s["id"], uc.sentence_text(block, s)) for s in uc.chunk_sentences(cid)]
        found = candidates(sentences, uc.italics(block), entries)
        if found:
            lines.append(f"{uc.chunk_label(cid)}: " + ", ".join(c["word"] for c in found))
    return lines


def block_b(profile: Profile, uc: UnitContext, chunk_ids: list[str], entries: list[dict[str, Any]],
            preset: str | None, hint: str | None, variant: int | None, extra: str | None = None) -> str:
    n_prev = int(profile.context.get("preceding_blocks", 2))
    first = chunk_ids[0]
    sections = []
    if entries:
        sections.append(f"<glossary>\n{glossary_lines(entries, labels=True)}\n</glossary>")
    else:
        sections.append("<glossary>\nNo glossary terms are supplied for these chunks.\n</glossary>")
    prev = uc.preceding_blocks(first, n_prev)
    if prev:
        prev_text = "\n\n".join(f"[{uc.block_tag(b)}] {uc.block_text(b)}" for b in prev)
        sections.append(f"<preceding_paragraphs note=\"source text, context only\">\n{prev_text}\n</preceding_paragraphs>")
    c = uc.chunk(first)
    if c["seq"] > 0:
        first_s = uc.chunk_sentences(first)[0]
        eb_block = uc.block(c["block_id"])
        earlier = " ".join(uc.sentence_text(eb_block, s) for s in uc.sentences[c["block_id"]]
                           if s["seq"] < first_s["seq"]).strip()
        sections.append(f"<same_paragraph_before note=\"source text, context only\">\n{earlier}\n</same_paragraph_before>")
    sections.append(f"<target_chunks>\n{target_text(uc, chunk_ids)}\n</target_chunks>")
    found = candidate_lines(uc, chunk_ids, entries)
    if found:
        sections.append("<foreign_word_candidates>\n" + "\n".join(found) + "\n</foreign_word_candidates>")
    if preset:
        sections.append(f"<style_preset>\nStyle request (style only; the fidelity rules still apply): "
                        f"{profile.preset(preset).instruction}\n</style_preset>")
    if hint:
        sections.append(hint_block(hint))
    if variant is not None:
        sections.append(f"<variant>Fresh rendering requested (variant {variant}).</variant>")
    if extra:
        sections.append(extra)
    labels = ", ".join(uc.chunk_label(cid) for cid in chunk_ids)
    sections.append(f"Render the target chunk{'s' if len(chunk_ids) > 1 else ''} {labels} now.")
    return "\n\n".join(sections)


def output_system(profile: Profile, prompt_id: str) -> str:
    """A rendering system prompt followed by the description of the output fields."""
    return profile.system_prompt(prompt_id) + "\n" + profile.system_prompt(OUTPUT_CONTRACT)


def chunk_system(profile: Profile) -> str:
    return output_system(profile, INSTRUCTIONS)


def _follow_up(user: dict[str, Any], prior: Any, body: str) -> list[dict[str, Any]]:
    """The request, the output it produced, and what was wrong with it."""
    return [user,
            {"role": "assistant", "content": [{"type": "text", "text": json.dumps(prior, ensure_ascii=False)}]},
            {"role": "user", "content": [{"type": "text", "text": body}]}]


def _feedback_body(profile: Profile, problems: list[str]) -> str:
    return fill_placeholders(profile.prompt(FEEDBACK).body, {
        **profile.placeholder_values(), "problems": "\n".join(f"- {p}" for p in problems)}).strip()


def build_chunk_request(profile: Profile, model: str, uc: UnitContext, chunk_ids: list[str],
                        preread: dict[str, Any] | None, glossary: list[dict[str, Any]], *,
                        preset: str | None = None, hint: str | None = None, variant: int | None = None,
                        repair: tuple[Any, list[str]] | None = None, purpose: str | None = None,
                        feedback: tuple[Any, list[str]] | None = None) -> ChunkRequest:
    order = {c["id"]: i for i, c in enumerate(uc.chunks)}
    chunk_ids = sorted(chunk_ids, key=lambda cid: order[cid])
    entries = sorted(glossary, key=lambda e: (e.get("key") or e["term"].casefold()))
    labels = {f"g{n}": e for n, e in enumerate(entries, start=1)}
    user = {"role": "user", "content": [
        block_a(uc, preread),
        {"type": "text", "text": block_b(profile, uc, chunk_ids, entries, preset, hint, variant)},
    ]}
    messages = [user]
    prompt_id = INSTRUCTIONS
    kind = "render"
    meta: dict[str, Any] = {"kind": kind, "chunks": [uc.chunk_label(c) for c in chunk_ids]}
    if repair is not None:
        prior, errors = repair
        repair_prompt = profile.prompt("render_repair")
        body = fill_placeholders(repair_prompt.body, {
            **profile.placeholder_values(), "errors": "\n".join(f"- {e}" for e in errors)}).strip()
        messages = _follow_up(user, prior, body)
        prompt_id = "render_repair"
        kind = "render_repair"
        meta["kind"] = kind
        meta["attempt"] = 2
    if feedback is not None:
        prior, problems = feedback
        messages = _follow_up(user, prior, _feedback_body(profile, problems))
        prompt_id = FEEDBACK
        kind = "render_repair"       # logged as a repair; the prompt id tells the two apart
        meta["kind"] = FEEDBACK
        meta["attempt"] = 2
    for k, v in (("preset", preset), ("hint", hint), ("variant", variant)):
        if v not in (None, ""):
            meta[k] = v
    prev_blocks = uc.preceding_blocks(chunk_ids[0], int(profile.context.get("preceding_blocks", 2)))
    request = _base(
        profile, kind, prompt_id, model,
        model_params(profile, profile.model.render_effort, profile.model.max_tokens_render,
                     preset=preset, hint=hint, variant=variant),
        chunk_system(profile), messages, "rendering-output",
        {"reading_unit_text": uc.unit["text_sha256"],
         "chunk_text": [uc.chunk_text_sha(c) for c in chunk_ids],
         "preread_version": (preread or {}).get("id"),
         "glossary_entry_versions": [e["version_id"] for e in entries],
         "preceding_blocks": [uc.block_text_sha(b) for b in prev_blocks],
         "instructions_version": profile.prompt(INSTRUCTIONS).version,
         "output_contract": profile.prompt(OUTPUT_CONTRACT).version},
        meta)
    if purpose and repair is None and feedback is None:
        request.purpose = purpose  # e.g. eval_render; not part of the request hash
    return ChunkRequest(request=request, contexts=[uc.context(c) for c in chunk_ids], glossary=labels,
                        chunk_ids=chunk_ids)


# --- single-sentence regeneration ---------------------------------------------------------------

@dataclass
class SentenceRequest:
    request: ModelRequest
    context: ChunkContext
    glossary: dict[str, dict[str, Any]]
    chunk_id: str
    version: dict[str, Any]
    target_index: int
    target_rid: str  # prompt id of the sentence to replace, e.g. "r2"


def build_sentence_request(profile: Profile, model: str, uc: UnitContext, chunk_id: str,
                           preread: dict[str, Any] | None, glossary: list[dict[str, Any]], version: dict[str, Any],
                           rendered_sentence_id: str, *, preset: str | None = None, hint: str | None = None,
                           repair: tuple[Any, list[str]] | None = None, purpose: str | None = None,
                           feedback: tuple[Any, list[str]] | None = None) -> SentenceRequest:
    idx = next((i for i, s in enumerate(version["sentences"]) if s["id"] == rendered_sentence_id), None)
    if idx is None:
        raise KeyError(rendered_sentence_id)
    entries = sorted(glossary, key=lambda e: (e.get("key") or e["term"].casefold()))
    labels = {f"g{n}": e for n, e in enumerate(entries, start=1)}
    sent_labels = {s["id"]: s["label"] for s in uc.chunk_sentences(chunk_id)}
    target_rid = f"r{idx + 1}"
    current = "\n".join(
        f"[r{i + 1}] (covers {', '.join(sent_labels[c] for c in s['covers'])}) {s['text']}"
        for i, s in enumerate(version["sentences"]))
    target_covers = ", ".join(sent_labels[c] for c in version["sentences"][idx]["covers"])
    extra = (f"<current_rendering>\n{current}\n</current_rendering>\n\n"
             f"Regenerate only rendered sentence {target_rid}. Its replacement must restate exactly the source "
             f"sentence(s) {target_covers}, and list them in \"covers\".")
    b = block_b(profile, uc, [chunk_id], entries, preset, hint, None, extra=extra)
    b = b.rsplit("\n\n", 1)[0] + f"\n\nReturn the replacement for {target_rid} in chunk {uc.chunk_label(chunk_id)} now."
    user = {"role": "user", "content": [block_a(uc, preread), {"type": "text", "text": b}]}
    messages = [user]
    prompt_id, kind = "render_sentence", "render_sentence"
    meta: dict[str, Any] = {"kind": kind, "chunks": [uc.chunk_label(chunk_id)], "sentence": target_rid}
    if repair is not None:
        prior, errors = repair
        body = fill_placeholders(profile.prompt("render_repair").body, {
            **profile.placeholder_values(), "errors": "\n".join(f"- {e}" for e in errors)}).strip()
        messages = _follow_up(user, prior, body)
        meta["attempt"] = 2
        meta["kind"] = "render_repair"
    if feedback is not None:
        prior, problems = feedback
        messages = _follow_up(user, prior, _feedback_body(profile, problems))
        prompt_id = FEEDBACK
        meta["attempt"] = 2
        meta["kind"] = FEEDBACK
    for k, v in (("preset", preset), ("hint", hint)):
        if v not in (None, ""):
            meta[k] = v
    prev_blocks = uc.preceding_blocks(chunk_id, int(profile.context.get("preceding_blocks", 2)))
    request = _base(
        profile, "render_sentence" if repair is None and feedback is None else "render_repair", prompt_id, model,
        model_params(profile, profile.model.render_effort, profile.model.max_tokens_render,
                     preset=preset, hint=hint, sentence=target_rid),
        output_system(profile, "render_sentence"), messages, "rendering-output",
        {"reading_unit_text": uc.unit["text_sha256"], "chunk_text": [uc.chunk_text_sha(chunk_id)],
         "preread_version": (preread or {}).get("id"), "rendering_version": version["id"],
         "glossary_entry_versions": [e["version_id"] for e in entries],
         "preceding_blocks": [uc.block_text_sha(x) for x in prev_blocks],
         "output_contract": profile.prompt(OUTPUT_CONTRACT).version},
        meta)
    if purpose and repair is None and feedback is None:
        request.purpose = purpose
    return SentenceRequest(request=request, context=uc.context(chunk_id), glossary=labels, chunk_id=chunk_id,
                           version=version, target_index=idx, target_rid=target_rid)
