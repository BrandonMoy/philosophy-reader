"""Source overlap, its automatic waiver, and the length ratio (specs/003 research R1)."""

from __future__ import annotations

import re
from typing import Any, Iterable

from philreader.glossary.protected import entry_forms, extract

MIN_UNPROTECTED_WORDS = 12
MAX_COPIED_PHRASES = 3
_WORD = re.compile(r"\w+(?:[-'’]\w+)*")
_QUOTED = re.compile(r"“[^”]*”|\"[^\"]*\"|‘[^’]*’(?!\w)")


def _words(text: str) -> list[re.Match]:
    return list(_WORD.finditer(text))


def _tokens(text: str, terms: list[list[str]]) -> list[str]:
    """Lowercased words; each protected term (longest first) is one token."""
    words = [m.group().casefold() for m in _words(text)]
    out, i = [], 0
    while i < len(words):
        for term in terms:
            if words[i:i + len(term)] == term:
                out.append(" ".join(term))
                i += len(term)
                break
        else:
            out.append(words[i])
            i += 1
    return out


def measure(rendering: str, paragraph: str, row: str, entries: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """``paragraph`` is what the overlap is measured against; ``row`` is the part of it this rendering restates."""
    entries = list(entries)
    protected = extract(paragraph, entries)
    spans = (protected.glossary_forms + protected.hyphenated_coinages + protected.capitalized_terms
             + protected.bracketed + protected.non_latin)
    quoted = [(m.start(), m.end()) for m in _QUOTED.finditer(paragraph)]
    covered = [(s.start, s.end) for s in spans] + quoted
    words = _words(paragraph)
    held = sum(1 for w in words if any(a < w.end() and w.start() < b for a, b in covered))
    waiver = None
    if len(words) < MIN_UNPROTECTED_WORDS:
        waiver = "very_short"
    elif held * 2 >= len(words):
        waiver = "mostly_protected"
    elif len(words) - held < MIN_UNPROTECTED_WORDS:
        waiver = "very_short"

    row_words = len(_words(row))
    ratio = round(len(_words(rendering)) / row_words, 3) if row_words else None
    if waiver:
        return {"overlap": None, "waiver": waiver, "length_ratio": ratio, "copied": []}

    forms = {f for e in entries for f in entry_forms(e)} | {s.text for s in spans}
    terms = sorted(([m.group().casefold() for m in _words(f)] for f in forms), key=len, reverse=True)
    terms = [t for t in terms if t]
    source = _tokens(paragraph, terms)
    known = {tuple(source[i:i + 3]) for i in range(len(source) - 2)}
    tokens = _tokens(rendering, terms)
    hits = [tuple(tokens[i:i + 3]) in known for i in range(len(tokens) - 2)]
    overlap = sum(hits) / len(hits) if hits else 0.0

    runs, start = [], None
    for i, hit in enumerate(hits + [False]):
        if hit and start is None:
            start = i
        elif not hit and start is not None:
            runs.append(" ".join(tokens[start:i + 2]))
            start = None
    copied = sorted(runs, key=len, reverse=True)[:MAX_COPIED_PHRASES]
    return {"overlap": overlap, "waiver": None, "length_ratio": ratio, "copied": copied}
