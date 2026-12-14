"""Effective text: the original block text with every correction in force applied (research R2, R8).

``Block.text`` and ``SourceSentence`` are never changed (Principle II). The text a reader sees, and the text a
rendering is made from, is *computed*: the original with the corrections in force applied. The same pass
returns an offset map so positions can be converted in both directions. Sentence boundaries come from the
original segmentation and do not move, so alignments and chunk membership stay valid.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from philreader.db.connection import Database, sha256_nfc
from philreader.db.repo import corrections as corr_repo


@dataclass(frozen=True)
class InForce:
    """One correction that changes the text."""
    orig_start: int
    orig_end: int
    replacement: str
    correction_id: str | None = None
    kind: str = "misread"
    status: str = "applied"
    original: str = ""
    confidence: str = "confident"


@dataclass(frozen=True)
class Segment:
    orig_start: int
    orig_end: int
    eff_start: int
    eff_end: int


@dataclass(frozen=True)
class OffsetMap:
    """Converts offsets between the original and the effective text (half-open positions)."""
    segments: tuple[Segment, ...] = ()

    def to_effective(self, offset: int, *, end: bool = False) -> int:
        delta = 0
        for s in self.segments:
            if offset <= s.orig_start:
                break
            if offset >= s.orig_end:
                delta = s.eff_end - s.orig_end
                continue
            return s.eff_end if end else s.eff_start      # strictly inside a changed span
        return offset + delta

    def to_original(self, offset: int, *, end: bool = False) -> int:
        delta = 0
        for s in self.segments:
            if offset <= s.eff_start:
                break
            if offset >= s.eff_end:
                delta = s.eff_end - s.orig_end
                continue
            return s.orig_end if end else s.orig_start
        return offset - delta


@dataclass(frozen=True)
class Applied:
    text: str
    offset_map: OffsetMap
    spans: tuple[InForce, ...]


def apply_corrections(original: str, spans: list[InForce]) -> Applied:
    """Apply corrections left to right. Never mutates ``original``."""
    ordered = sorted(spans, key=lambda s: (s.orig_start, s.orig_end))
    out: list[str] = []
    segments: list[Segment] = []
    pos = 0
    out_len = 0
    for s in ordered:
        if s.orig_start < 0 or s.orig_end > len(original) or s.orig_end <= s.orig_start:
            raise ValueError(f"correction out of range: {s.orig_start}-{s.orig_end} of {len(original)}")
        if s.orig_start < pos:
            raise ValueError(f"corrections overlap at {s.orig_start}")
        gap = original[pos:s.orig_start]
        out.append(gap)
        out_len += len(gap)
        out.append(s.replacement)
        segments.append(Segment(s.orig_start, s.orig_end, out_len, out_len + len(s.replacement)))
        out_len += len(s.replacement)
        pos = s.orig_end
    out.append(original[pos:])
    return Applied("".join(out), OffsetMap(tuple(segments)), tuple(ordered))


@dataclass
class Mark:
    """A corrected or uncertain span, in effective-text coordinates."""
    id: str | None
    kind: str                       # "corrected" | "uncertain"
    status: str
    start: int
    end: int
    original: str
    replacement: str | None
    confidence: str
    suggestion: str | None
    note: str | None
    sentence_id: str | None
    orig_start: int
    orig_end: int
    ai_generated: bool

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class EffectiveBlock:
    block_id: str
    original: str
    text: str
    offset_map: OffsetMap
    marks: list[Mark] = field(default_factory=list)


_CACHE: dict[str, tuple[Any, EffectiveBlock]] = {}


def _stamp(db: Database, block_id: str) -> tuple:
    c = db.one("SELECT COUNT(*) AS n, COALESCE(MAX(id), '') AS m FROM corrections WHERE block_id = ?", (block_id,))
    d = db.one("SELECT COUNT(*) AS n, COALESCE(MAX(id), '') AS m FROM correction_decisions WHERE block_id = ?",
               (block_id,))
    return (id(db), c["n"], c["m"], d["n"], d["m"])


def effective_block(db: Database, block_id: str) -> EffectiveBlock:
    stamp = _stamp(db, block_id)
    cached = _CACHE.get(block_id)
    if cached and cached[0] == stamp:
        return cached[1]
    row = db.one("SELECT text FROM blocks WHERE id = ?", (block_id,))
    if row is None:
        raise KeyError(block_id)
    original = row["text"]
    states = corr_repo.span_states(db, block_id)
    in_force = [InForce(s.orig_start, s.orig_end, s.text_used, s.correction["id"] if s.correction else None,
                        s.correction["kind"] if s.correction else "other", s.status,
                        s.correction["original"] if s.correction else original[s.orig_start:s.orig_end],
                        s.correction["confidence"] if s.correction else "confident")
                for s in states if s.in_force and s.text_used is not None]
    # Defensive: drop a later span that overlaps an earlier one (the repository refuses to store such pairs).
    clean: list[InForce] = []
    for s in sorted(in_force, key=lambda s: (s.orig_start, s.orig_end)):
        if clean and s.orig_start < clean[-1].orig_end:
            continue
        clean.append(s)
    applied = apply_corrections(original, clean)
    m = applied.offset_map
    marks: list[Mark] = []
    for s in states:
        c = s.correction or {}
        if s.in_force and s.text_used is not None and any(f.orig_start == s.orig_start for f in clean):
            start, end = m.to_effective(s.orig_start), m.to_effective(s.orig_end, end=True)
            reader_text = s.status == "edited" or (s.decision and s.decision.get("author") == "reader"
                                                    and s.status == "edited")
            marks.append(Mark(c.get("id"), "corrected", s.status, start, end, original[s.orig_start:s.orig_end],
                              s.text_used, c.get("confidence", "confident"), c.get("suggestion"), c.get("note"),
                              c.get("sentence_id"), s.orig_start, s.orig_end, not reader_text))
        elif s.status == "uncertain":
            marks.append(Mark(c.get("id"), "uncertain", s.status, m.to_effective(s.orig_start),
                              m.to_effective(s.orig_end, end=True), original[s.orig_start:s.orig_end], None,
                              "uncertain", c.get("suggestion"), c.get("note"), c.get("sentence_id"),
                              s.orig_start, s.orig_end, True))
    marks.sort(key=lambda k: (k.start, k.end))
    result = EffectiveBlock(block_id, original, applied.text, m, marks)
    _CACHE[block_id] = (stamp, result)
    return result


def sentence_spans(db: Database, block_id: str) -> list[tuple[int, int]]:
    rows = db.all('SELECT start, "end" AS e FROM source_sentences WHERE block_id = ? ORDER BY seq', (block_id,))
    return [(r["start"], r["e"]) for r in rows]


def effective_span(eb: EffectiveBlock, start: int, end: int) -> tuple[int, int]:
    return eb.offset_map.to_effective(start), eb.offset_map.to_effective(end, end=True)


def localize_terms(eb: EffectiveBlock, terms: list[dict[str, Any]], start: int, end: int) -> None:
    """Stored term offsets are positions in the original block; the reading view works chunk-relative.

    ``start``/``end`` are the chunk's original span. ``s_start``/``s_end`` become positions in the corrected
    chunk text; ``orig_s_start``/``orig_s_end`` serve the original-extraction view."""
    base, _ = effective_span(eb, start, end)
    for t in terms:
        a, b = t["s_start"], t["s_end"]
        t["orig_s_start"], t["orig_s_end"] = a - start, b - start
        t["s_start"] = eb.offset_map.to_effective(a) - base
        t["s_end"] = eb.offset_map.to_effective(b, end=True) - base


def chunk_original_span(db: Database, chunk_id: str) -> tuple[str, int, int]:
    """``(block_id, start, end)`` of a chunk in the original block text."""
    chunk = db.one("SELECT block_id, first_sentence_seq, last_sentence_seq FROM chunks WHERE id = ?", (chunk_id,))
    if chunk is None:
        raise KeyError(chunk_id)
    spans = sentence_spans(db, chunk["block_id"])
    return chunk["block_id"], spans[chunk["first_sentence_seq"]][0], spans[chunk["last_sentence_seq"]][1]


def effective_sentence_text(db: Database, block_id: str, seq: int) -> str:
    eb = effective_block(db, block_id)
    s, e = sentence_spans(db, block_id)[seq]
    a, b = effective_span(eb, s, e)
    return eb.text[a:b]


def effective_chunk_text(db: Database, chunk_id: str) -> str:
    chunk = db.one("SELECT block_id, first_sentence_seq, last_sentence_seq FROM chunks WHERE id = ?", (chunk_id,))
    if chunk is None:
        raise KeyError(chunk_id)
    eb = effective_block(db, chunk["block_id"])
    spans = sentence_spans(db, chunk["block_id"])
    a, _ = effective_span(eb, *spans[chunk["first_sentence_seq"]])
    _, b = effective_span(eb, *spans[chunk["last_sentence_seq"]])
    return eb.text[a:b]


def effective_chunk_hash(db: Database, chunk_id: str) -> str:
    return sha256_nfc(effective_chunk_text(db, chunk_id))
