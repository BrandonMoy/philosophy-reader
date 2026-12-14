"""Readings of damaged text that were not reported, or could not be placed (specs/003 research R12).

Detection is partial: a misreading that is itself a real word is not caught."""

from __future__ import annotations

import re
from typing import Any

from philreader.checks.foreign import is_english, looks_damaged
from philreader.glossary.protected import entry_forms, find_forms

_SPLIT = re.compile(r"[\s—–/…]+|\.{3}|(?<=[^\d])[,;:](?=\S)")
_EDGES = ".,;:!?\"'“”‘’()[]{}«»-"
_MARKERS = "0123456789*†‡§¹²³⁴⁵⁶⁷⁸⁹⁰"
_STRAY = re.compile(r"[~^|\\<>=*#@$%&+_{}\[\]]")
_NUMBERLIKE = re.compile(r"^§*(?:\d+(?:st|nd|rd|th|s)?|\d+[a-z]?|[A-Za-z]{1,3}\.?\d+[a-z]?)$")
_WORDISH = re.compile(r"^[^\W\d_]+(?:[-'’][^\W\d_]+)*$")


def _kept(word: str, rendering: str) -> bool:
    return bool(word) and bool(find_forms([word], rendering, ignore_case=True))


def check(*, sentences: list[tuple[str, str]], rendering: str, reported: list[dict[str, Any]],
          unplaced: list[dict[str, Any]], entries: list[dict[str, Any]],
          candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = [{"source": u["source"], "source_sentence_id": u.get("source_sentence_id"), "reason": "unplaced"}
           for u in unplaced]
    listed = {u["source"] for u in unplaced}
    read = [r["word"] for r in reported]
    forms = {f.casefold() for e in entries for f in entry_forms(e)}
    foreign = {w.casefold() for c in candidates for w in re.split(r"[\s-]+", c["word"]) + [c["word"]]}
    for sid, text in sentences:
        for raw in _SPLIT.split(text):
            token = raw.strip(_EDGES)
            if not token or token in listed or not any(c.isalpha() for c in token) or _NUMBERLIKE.match(token):
                continue
            if any(token in r or r in token for r in read) or token.casefold() in forms or _kept(token, rendering):
                continue
            base = token.rstrip(_MARKERS)
            if base != token and _WORDISH.match(base) and _kept(base, rendering):
                continue  # a footnote marker stuck to the end of a kept word
            damaged = bool(_STRAY.search(token)) or any(c.isdigit() for c in token) or looks_damaged(token)
            unknown = bool(_WORDISH.match(token)) and not is_english(token) and token.casefold() not in foreign \
                and not token[0].isupper()
            if damaged or unknown:
                listed.add(token)
                out.append({"source": token, "source_sentence_id": sid, "reason": "unreported"})
    return out
