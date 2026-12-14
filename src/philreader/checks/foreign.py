"""Foreign-word candidates: brackets, italics, script, words outside the English list, and glossary entries of
kind ``foreign`` (specs/003 research R10). Detection is noisy on purpose; the model may declare a candidate
not foreign."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from philreader.glossary.protected import Span, entry_forms, find_forms, non_latin, sentence_initial, words

WORD_LIST = Path(__file__).resolve().parents[1] / "glossary" / "english_words.txt"
MAX_WORDS = 5
_BRACKETED = re.compile(r"\[([^\[\]]*)\]")
_EDITORIAL = re.compile(r"^\s*(unclear|probably|sic)\b", re.IGNORECASE)
_DAMAGED_CAPITAL = re.compile(r"^[a-z]+[A-Z]")


@lru_cache(maxsize=1)
def english_words() -> frozenset[str]:
    return frozenset(WORD_LIST.read_text(encoding="utf-8").split())


@lru_cache(maxsize=1)
def word_list_hash() -> str:
    return hashlib.sha256(WORD_LIST.read_bytes()).hexdigest()


def is_english(word: str) -> bool:
    known = english_words()
    word = word.replace("’", "'")
    for w in (word, word[:-2] if word.lower().endswith("'s") else word):
        if w in known or w.lower() in known:
            return True
    parts = word.split("-")
    return len(parts) > 1 and all(is_english(p) for p in parts if p)


def looks_damaged(token: str) -> bool:
    """An internal capital in a lowercase word is extraction damage, not a foreign word."""
    return bool(_DAMAGED_CAPITAL.match(token))


def _phrase_ok(phrase: str) -> bool:
    return (any(c.isalpha() for c in phrase) and len(phrase.split()) <= MAX_WORDS
            and not _EDITORIAL.match(phrase))


def _overlaps(a: Span, spans: list[Span]) -> bool:
    return any(a.start < s.end and s.start < a.end for s in spans)


def candidates(sentences: list[tuple[str, str]], italics: list[str],
               entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``[{word, source_sentence_id}]`` in reading order, one per distinct word per row.

    ``sentences`` are ``(id, text)``; a glossary term that is not marked ``foreign`` is never a candidate."""
    foreign_forms = [f for e in entries if e.get("kind") == "foreign" for f in entry_forms(e)]
    term_forms = [f for e in entries if e.get("kind") != "foreign" for f in entry_forms(e)]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for sid, text in sentences:
        found: list[Span] = find_forms(foreign_forms, text)
        terms = find_forms(term_forms, text)

        def add(span: Span) -> None:
            if not _overlaps(span, found) and not _overlaps(span, terms):
                found.append(span)

        for m in _BRACKETED.finditer(text):
            inner = m.group(1).strip()
            if _phrase_ok(inner):
                start = text.index(inner, m.start())
                add(Span(start, start + len(inner), inner))
        for span in find_forms([p for p in italics if _phrase_ok(p)], text):
            add(span)
        bracketed = [(m.start(), m.end()) for m in _BRACKETED.finditer(text)]
        for w in words(text):
            if any(a <= w.start < b for a, b in bracketed):
                continue
            if (w.start and text[w.start - 1].isdigit()) or (w.end < len(text) and text[w.end].isdigit()):
                continue  # a number stuck to the word: damage or a footnote marker (see checks.readings)
            if non_latin(w.text):
                add(w)
                continue
            if len(w.text) < 2 or looks_damaged(w.text) or is_english(w.text):
                continue
            if w.text[0].isupper() and not sentence_initial(text, w.start):
                continue
            add(w)
        for span in sorted(found, key=lambda s: s.start):
            key = span.text.casefold()
            if key not in seen:
                seen.add(key)
                out.append({"word": span.text, "source_sentence_id": sid})
    return out
