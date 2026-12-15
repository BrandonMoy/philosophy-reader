"""Deterministic validator for chunk renderings (research R10, FR-014, FR-016).

``validate_rendering`` is a pure function: it either returns the resolved sentences (with
source-sentence ids) and term occurrences (with offsets), or a list of plain-language errors.
Nothing is stored unless validation passes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceSentenceRef:
    id: str
    label: str
    start: int  # offsets into the context's block_text
    end: int


@dataclass
class ChunkContext:
    chunk_id: str
    label: str
    block_text: str
    sentences: list[SourceSentenceRef]
    surrounding_text: str = ""  # chunk + preceding blocks' source, for term relevance
    offset_map: Any = None      # set when block_text is the corrected text (repair OffsetMap)

    def original_span(self, start: int, end: int) -> tuple[int, int]:
        """Offsets in block_text -> offsets in the stored, never-changed block text."""
        if self.offset_map is None:
            return start, end
        return self.offset_map.to_original(start), self.offset_map.to_original(end, end=True)

    @property
    def text(self) -> str:
        return self.block_text[self.sentences[0].start:self.sentences[-1].end]

    def sentence_text(self, ref: SourceSentenceRef) -> str:
        return self.block_text[ref.start:ref.end]


@dataclass
class ValidationResult:
    label: str
    ok: bool
    errors: list[str] = field(default_factory=list)
    sentences: list[dict[str, Any]] = field(default_factory=list)  # [{text, covers:[source ids], author}]
    terms: list[dict[str, Any]] = field(default_factory=list)
    text: str = ""
    annotations: list[dict[str, Any]] = field(default_factory=list)  # glosses, readings, notes, declarations
    unplaced: list[dict[str, Any]] = field(default_factory=list)     # reported readings that did not resolve
    notes: list[dict[str, Any]] = field(default_factory=list)        # interpretive notes (specs/004)
    role: str | None = None                                          # what the chunk does in its paragraph
    dropped_notes: int = 0


def validate_rendering(ctx: ChunkContext, glossary: dict[str, dict[str, Any]], output: Any) -> ValidationResult:
    """Validate one chunk's output against rules 1-6.

    ``glossary`` maps prompt labels (``g1``...) to supplied entries
    ``{entry_id, version_id, origin, rendered_as, surface_forms}``.
    """
    label = ctx.label
    errors: list[str] = []
    if not isinstance(output, dict):
        return ValidationResult(label, False, [f"{label}: the output for this chunk is not an object"])
    raw_sentences = output.get("sentences")
    if not isinstance(raw_sentences, list) or not raw_sentences:
        return ValidationResult(label, False, [f"{label}: no rendered sentences"])

    by_label = {s.label: s for s in ctx.sentences}
    seen_ids: set[str] = set()
    resolved: list[dict[str, Any]] = []
    rid_index: dict[str, int] = {}
    covered: set[str] = set()
    for n, item in enumerate(raw_sentences):
        if not isinstance(item, dict):
            errors.append(f"{label}: rendered sentence {n + 1} is not an object")
            continue
        rid = str(item.get("id", "")).strip()
        text = item.get("text")
        covers = item.get("covers")
        where = f"{label} {rid or f'#{n + 1}'}"
        if not rid:
            errors.append(f"{where}: rendered sentence has no id")
        elif rid in seen_ids:
            errors.append(f"{where}: duplicate rendered sentence id {rid}")
        seen_ids.add(rid)
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{where}: rendered sentence text is empty")
            text = ""
        if not isinstance(covers, list) or not covers:
            errors.append(f"{where}: rendered sentence covers no source sentence")
            covers = []
        ids: list[str] = []
        for c in covers:
            ref = by_label.get(str(c))
            if ref is None:
                errors.append(f"{where}: covers {c}, which is not in this chunk (only "
                              f"{', '.join(by_label)} may be covered)")
                continue
            if ref.id not in ids:
                ids.append(ref.id)
            covered.add(ref.label)
        rid_index[rid] = len(resolved)
        resolved.append({"rid": rid, "text": (text or "").strip(), "covers": ids, "author": "ai"})

    for s in ctx.sentences:
        if s.label not in covered:
            errors.append(f"{label}: source sentence {s.label} is not covered by any rendered sentence")

    terms: list[dict[str, Any]] = []
    annotations: list[dict[str, Any]] = []
    unplaced: list[dict[str, Any]] = []
    if not errors:
        from philreader.render.terms import check_required_terms, resolve_annotations, resolve_terms

        annotations, unplaced = resolve_annotations(ctx, glossary, output, resolved, rid_index)
        ordinary = output.get("ordinary_sense")
        term_errors, terms = resolve_terms(ctx, glossary, output.get("terms") or [], resolved, rid_index)
        errors.extend(term_errors)
        errors.extend(check_required_terms(ctx, glossary, resolved,
                                           frozenset(str(x) for x in ordinary) if isinstance(ordinary, list)
                                           else frozenset()))

    if errors:
        return ValidationResult(label, False, errors)
    from philreader.render.terms import paragraph_role, resolve_notes

    notes, dropped = resolve_notes(ctx, output)
    sentences = [{"text": s["text"], "covers": s["covers"], "author": "ai"} for s in resolved]
    return ValidationResult(label, True, [], sentences, terms, " ".join(s["text"] for s in sentences),
                            annotations, unplaced, notes, paragraph_role(output), dropped)


def validate_batch(contexts: list[ChunkContext], glossary: dict[str, dict[str, Any]],
                   output: Any) -> tuple[dict[str, ValidationResult], list[str]]:
    """Validate a (possibly batched) response. Returns per-chunk results and batch-level errors."""
    results: dict[str, ValidationResult] = {}
    batch_errors: list[str] = []
    chunks = output.get("chunks") if isinstance(output, dict) else None
    if not isinstance(chunks, list):
        msg = "the output has no 'chunks' list"
        return {c.label: ValidationResult(c.label, False, [f"{c.label}: {msg}"]) for c in contexts}, [msg]
    wanted = {c.label for c in contexts}
    by_label: dict[str, list[Any]] = {}
    for item in chunks:
        lab = item.get("chunk") if isinstance(item, dict) else None
        if lab not in wanted:
            batch_errors.append(f"the output contains chunk {lab!r}, which was not requested")
            continue
        by_label.setdefault(lab, []).append(item)
    for c in contexts:
        items = by_label.get(c.label, [])
        if not items:
            results[c.label] = ValidationResult(c.label, False, [f"{c.label}: chunk missing from the output"])
        elif len(items) > 1:
            results[c.label] = ValidationResult(c.label, False, [f"{c.label}: chunk appears more than once"])
        else:
            results[c.label] = validate_rendering(c, glossary, items[0])
    return results, batch_errors
