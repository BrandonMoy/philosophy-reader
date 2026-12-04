"""Rule-based sentence segmenter returning code-point spans (research R5).

Spans are half-open ``(start, end)`` offsets into the immutable block text. They are
contiguous and non-overlapping, and together cover the text apart from the whitespace
between sentences. The text itself is never changed.
"""

from __future__ import annotations

import re
from pathlib import Path

TERMINALS = ".?!"
ELLIPSIS = "…"
CLOSERS = "\"'”’)]»"
QUOTE_CLOSERS = "\"'”’»"
OPENERS = "\"'“‘([«"
_INITIAL_RE = re.compile(r"^[A-Z]\.$")
_HAS_LETTER_RE = re.compile(r"[^\W\d_]")
_ROMAN_MARKER_RE = re.compile(r"^[(\[]?[IVXLCDM]{2,}\.[)\]]?$")


def load_abbreviations(path: Path | str) -> frozenset[str]:
    out = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(line)
    return frozenset(out)


def _preceding_token(text: str, i: int) -> str:
    """The whitespace-delimited token ending at ``text[i]`` (inclusive), minus leading openers."""
    j = i
    while j > 0 and not text[j - 1].isspace():
        j -= 1
    token = text[j:i + 1]
    return token.lstrip(OPENERS)


def _is_abbreviation(token: str, abbreviations: frozenset[str]) -> bool:
    if token in abbreviations:
        return True
    # A lowercase entry also matches its capitalized form at a sentence start ("Cf.").
    if token[:1].isupper() and (token[:1].lower() + token[1:]) in abbreviations:
        return True
    return bool(_INITIAL_RE.match(token))


def segment(text: str, abbreviations: frozenset[str] | set[str] = frozenset()) -> list[tuple[int, int]]:
    abbreviations = frozenset(abbreviations)
    n = len(text)
    spans: list[tuple[int, int]] = []
    start = 0
    while start < n and text[start].isspace():
        start += 1
    if start >= n:
        return spans

    depth = 0
    i = start
    while i < n:
        ch = text[i]
        if ch in "([":
            depth += 1
            i += 1
            continue
        if ch in ")]":
            depth = max(0, depth - 1)
            i += 1
            continue
        if ch not in TERMINALS and ch != ELLIPSIS:
            i += 1
            continue

        # A run of terminal punctuation, then any closing quotes/brackets.
        j = i
        while j < n and (text[j] in TERMINALS or text[j] == ELLIPSIS):
            j += 1
        run = text[i:j]
        k = j
        closed_quote = False
        while k < n and text[k] in CLOSERS:
            if text[k] in ")]":
                depth = max(0, depth - 1)
            if text[k] in QUOTE_CLOSERS:
                closed_quote = True
            k += 1
        if k >= n or not text[k].isspace():
            i = k
            continue
        m = k
        while m < n and text[m].isspace():
            m += 1
        if m >= n:
            break
        nxt = text[m]
        if depth > 0 or not (nxt.isupper() or nxt.isdigit() or nxt in OPENERS):
            i = k
            continue
        if (run.startswith("..") or ELLIPSIS in run) and not (closed_quote and nxt.isupper()):
            i = k
            continue
        if run == "." and k == j and _is_abbreviation(_preceding_token(text, i), abbreviations):
            i = k
            continue
        candidate = text[start:k]
        if not _HAS_LETTER_RE.search(candidate) or _ROMAN_MARKER_RE.match(candidate):
            # "§ 9.", "1.]", "II." markers are not sentences of their own.
            i = k
            continue
        spans.append((start, k))
        start = m
        i = m

    end = n
    while end > start and text[end - 1].isspace():
        end -= 1
    if end > start:
        spans.append((start, end))
    return spans


def split(text: str, abbreviations: frozenset[str] | set[str] = frozenset()) -> list[str]:
    return [text[s:e] for s, e in segment(text, abbreviations)]
