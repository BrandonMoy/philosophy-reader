"""Protected tokens: the words a rendering may not silently change (specs/003 research R4).

The one place term protection lives; ``checks/`` and ``repair/`` may both import it. It is pure: text,
glossary entries, and uncertain spans in; categorised spans out. No database, and no ``repair/``, ``ingest/``,
or ``render/`` imports.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterable

HYPHEN_COINAGE = re.compile(r"(?:[^\W\d_]+-){2,}[^\W\d_]+|[^\W\d_]+-[A-Z]")
_WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
_BRACKETED = re.compile(r"\[([^\[\]]*)\]")
_SENTENCE_END = ".?!:"
_OPENERS = " \t\r\n\"'“”‘’([{—–-"


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str


@dataclass
class Protected:
    glossary_forms: list[Span] = field(default_factory=list)
    bracketed: list[Span] = field(default_factory=list)
    non_latin: list[Span] = field(default_factory=list)
    hyphenated_coinages: list[Span] = field(default_factory=list)
    capitalized_terms: list[Span] = field(default_factory=list)


def non_latin(token: str) -> bool:
    for ch in token:
        if ch.isalpha() and ord(ch) > 0x24F and not unicodedata.name(ch, "").startswith("LATIN"):
            return True
    return False


def words(text: str) -> list[Span]:
    """Words; a hyphenated compound or a contraction is one word."""
    return [Span(m.start(), m.end(), m.group()) for m in _WORD.finditer(text)]


def sentence_initial(text: str, start: int) -> bool:
    i = start - 1
    while i >= 0 and text[i] in _OPENERS:
        i -= 1
    return i < 0 or text[i] in _SENTENCE_END


@lru_cache(maxsize=8192)
def _form_pattern(form: str, ignore_case: bool) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(form) + r"(?!\w)", re.IGNORECASE if ignore_case else 0)


def find_forms(forms: Iterable[str], text: str, *, ignore_case: bool = False) -> list[Span]:
    """Whole-word occurrences of any form; where forms overlap, the longest wins."""
    taken: list[Span] = []
    folded = text.lower() if ignore_case else text
    for form in sorted({f for f in forms if f}, key=lambda f: (-len(f), f)):
        if (form.lower() if ignore_case else form) not in folded:
            continue  # cheap rejection: most glossary forms are not in a given sentence
        for m in _form_pattern(form, ignore_case).finditer(text):
            if not any(s.start < m.end() and m.start() < s.end for s in taken):
                taken.append(Span(m.start(), m.end(), m.group()))
    return sorted(taken, key=lambda s: s.start)


def entry_forms(entry: dict[str, Any]) -> list[str]:
    forms = list(entry.get("surface_forms") or [entry["term"]])
    rendered = entry.get("rendered_as")
    if rendered and rendered not in forms:
        forms.append(rendered)
    return forms


def _coinage(token: str, forms: set[str]) -> bool:
    if "-" not in token:
        return False
    parts = token.split("-")
    return len(parts) >= 3 or any(p[:1].isupper() for p in parts) or token in forms


def extract(text: str, entries: Iterable[dict[str, Any]] = (), uncertain: Iterable[tuple[int, int]] = ()) -> Protected:
    """The protected spans of ``text``. Anything overlapping an ``uncertain`` span is left out."""
    forms = {f for e in entries for f in entry_forms(e)}
    bad = list(uncertain)

    def clean(spans: list[Span]) -> list[Span]:
        return [s for s in spans if not any(a < s.end and s.start < b for a, b in bad)]

    tokens = words(text)
    brackets = [(m.start(1), m.end(1)) for m in _BRACKETED.finditer(text)]
    result = Protected(glossary_forms=clean(find_forms(forms, text)))
    result.bracketed = clean([t for t in tokens if any(a <= t.start and t.end <= b for a, b in brackets)
                              and t.text.casefold() not in ("unclear", "probably", "sic")])
    result.non_latin = clean([t for t in tokens if non_latin(t.text)])
    result.hyphenated_coinages = clean([t for t in tokens if _coinage(t.text, forms)])
    result.capitalized_terms = clean([
        t for t in tokens
        if t.text[:1].isupper() and t.text.split("'")[0].split("’")[0] != "I"
        and not sentence_initial(text, t.start) and "-" not in t.text
        and not any(a <= t.start and t.end <= b for a, b in brackets)])
    return result
