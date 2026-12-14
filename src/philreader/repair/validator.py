"""Deterministic validator for repair proposals (specs/002-source-repair research R6).

The model names a sentence by label and quotes the damaged text; this module locates the quote, then
decides for each proposal whether it is stored as a confident fix, an uncertain span, a held proposal
(page over the change limit), or dropped. Nothing the model returns is applied unchecked.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

MAX_NOTE = 200
MAX_REPLACEMENT = 500
KINDS = ("misread", "run_together", "split_word", "stray_symbol", "other")
NOTE_PROTECTED = "looked foreign or technical"

_TOKEN_EDGE = re.compile(r"^[^\w\[\]]+|[^\w\[\]]+$")
_HYPHEN_COINAGE = re.compile(r"(?:[^\W\d_]+-){2,}[^\W\d_]+|[^\W\d_]+-[A-Z]")
_MARKUP = re.compile(r"[<>\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class GSentence:
    id: str
    label: str
    start: int            # offsets into the block's original text
    end: int


@dataclass
class GBlock:
    block_id: str
    text: str                                   # original block text
    sentences: list[GSentence]
    page_index: int | None = None
    fixed_offsets: list[int] = field(default_factory=list)   # page breaks and footnote marker offsets


@dataclass
class Located:
    block: GBlock
    sentence: GSentence
    start: int
    end: int
    ambiguous: bool = False


@dataclass
class ValidationResult:
    proposals: list[dict[str, Any]] = field(default_factory=list)
    dropped: list[dict[str, str]] = field(default_factory=list)
    held_pages: set[int] = field(default_factory=set)

    def counts(self) -> dict[str, int]:
        c = {"confident": 0, "uncertain": 0, "held": 0, "dropped": len(self.dropped)}
        for p in self.proposals:
            if p["held_for_review"]:
                c["held"] += 1
            else:
                c[p["confidence"]] += 1
        return c


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _non_latin(token: str) -> bool:
    for ch in token:
        if ch.isalpha() and ord(ch) > 0x24F and not unicodedata.name(ch, "").startswith("LATIN"):
            return True
    return False


def is_protected_token(token: str, protected: set[str]) -> bool:
    """Bracketed words, non-Latin script, hyphenated coinages, glossary terms and recurring tokens."""
    t = token.strip()
    if not t:
        return False
    if "[" in t or "]" in t:
        return True
    if _non_latin(t):
        return True
    core = _TOKEN_EDGE.sub("", t)
    if _HYPHEN_COINAGE.fullmatch(core):
        return True
    return core.lower() in protected


def _tokens_overlapping(text: str, start: int, end: int) -> list[str]:
    left = start
    while left > 0 and not text[left - 1].isspace():
        left -= 1
    right = end
    while right < len(text) and not text[right].isspace():
        right += 1
    return text[left:right].split()


def _locate(block: GBlock, sentence: GSentence, original: str, occurrence: int | None) -> Located | None:
    text = block.text[sentence.start:sentence.end]
    hits, pos = [], text.find(original)
    while pos != -1:
        hits.append(pos)
        pos = text.find(original, pos + 1)
    if not hits:
        return None
    ambiguous = len(hits) > 1 and not (occurrence and 1 <= occurrence <= len(hits))
    chosen = hits[(occurrence - 1) if (occurrence and 1 <= occurrence <= len(hits)) else 0]
    return Located(block, sentence, sentence.start + chosen, sentence.start + chosen + len(original), ambiguous)


def _size_problem(kind: str, original: str, replacement: str) -> str | None:
    if _MARKUP.search(replacement) or len(replacement) > MAX_REPLACEMENT:
        return "replacement is not plain text"
    if replacement == original:
        return "no change"
    if kind in ("run_together", "split_word"):
        if replacement.replace(" ", "") != original.replace(" ", ""):
            return "changes letters, not only spaces"
        if kind == "run_together" and len(replacement) <= len(original):
            return "run-together fix must add spaces"
        if kind == "split_word" and len(replacement) >= len(original):
            return "split-word fix must remove spaces"
        return None
    limit = max(2, int(0.4 * len(original)))
    if edit_distance(original, replacement) > limit:
        return "change too large for one misread word"
    return None


def validate(blocks: list[GBlock], proposals: list[dict[str, Any]], *, protected: set[str],
             sentence_lookup: dict[str, tuple[GBlock, GSentence]] | None = None,
             max_page_change: float = 0.15, page_words: dict[int, int] | None = None) -> ValidationResult:
    """``sentence_lookup`` maps a prompt label to (block, sentence); built from ``blocks`` when omitted."""
    if sentence_lookup is None:
        sentence_lookup = {s.label: (b, s) for b in blocks for s in b.sentences}
    result = ValidationResult()
    taken: dict[str, list[tuple[int, int]]] = {}
    for prop in proposals:
        label = prop.get("sentence", "")
        original = prop.get("original") or ""
        if label not in sentence_lookup:
            result.dropped.append({"sentence": label, "original": original, "reason": "unknown sentence label"})
            continue
        block, sentence = sentence_lookup[label]
        loc = _locate(block, sentence, original, prop.get("occurrence")) if original else None
        if loc is None:
            result.dropped.append({"sentence": label, "original": original,
                                   "reason": "quoted text not found in that sentence"})
            continue
        kind = prop.get("kind") if prop.get("kind") in KINDS else "other"
        replacement = prop.get("replacement")
        suggestion = prop.get("suggestion")
        note = (prop.get("note") or None)
        confident = prop.get("confidence") == "confident" and bool(replacement)
        out: dict[str, Any] = dict(block_id=block.block_id, sentence_id=sentence.id, orig_start=loc.start,
                                   orig_end=loc.end, original=original, replacement=None, suggestion=None,
                                   kind=kind, confidence="uncertain", note=note, held_for_review=False)
        problem = None
        block_text = block.text
        if any(is_protected_token(t, protected) for t in _tokens_overlapping(block_text, loc.start, loc.end)):
            problem, suggestion = NOTE_PROTECTED, None
        elif loc.ambiguous:
            problem = "could not tell which occurrence was meant"
        elif confident:
            if any(loc.start < off < loc.end for off in block.fixed_offsets):
                problem = "touches a page break or footnote marker"
            else:
                problem = _size_problem(kind, original, replacement)
        if problem:
            out["note"] = problem
            guess = suggestion or replacement
            if problem != NOTE_PROTECTED and guess and not _MARKUP.search(guess):
                out["suggestion"] = guess[:MAX_REPLACEMENT]
        elif confident:
            out["confidence"], out["replacement"] = "confident", replacement
        elif suggestion and not _MARKUP.search(suggestion):
            out["suggestion"] = suggestion[:MAX_REPLACEMENT]
        if any(a < loc.end and loc.start < b for a, b in taken.get(block.block_id, [])):
            result.dropped.append({"sentence": label, "original": original, "reason": "overlaps another proposal"})
            continue
        taken.setdefault(block.block_id, []).append((loc.start, loc.end))
        if out["note"] and len(out["note"]) > MAX_NOTE:
            out["note"] = out["note"][:MAX_NOTE]
        result.proposals.append(out)
    _apply_page_budget(result, blocks, max_page_change, page_words)
    return result


def _apply_page_budget(result: ValidationResult, blocks: list[GBlock], max_change: float,
                       page_words: dict[int, int] | None) -> None:
    by_block = {b.block_id: b for b in blocks}
    words: dict[int, int] = dict(page_words or {})
    if not page_words:
        for b in blocks:
            if b.page_index is not None:
                words[b.page_index] = words.get(b.page_index, 0) + len(b.text.split())
    changed: dict[int, int] = {}
    for p in result.proposals:
        page = by_block[p["block_id"]].page_index
        if page is not None and p["confidence"] == "confident":
            changed[page] = changed.get(page, 0) + max(1, len(p["original"].split()))
    for page, n in changed.items():
        if words.get(page) and n / words[page] > max_change:
            result.held_pages.add(page)
    for p in result.proposals:
        if by_block[p["block_id"]].page_index in result.held_pages and p["confidence"] == "confident":
            p["held_for_review"] = True
            p["note"] = "page over change limit"
