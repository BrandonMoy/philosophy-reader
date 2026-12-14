"""Silent substitution of protected terms, sentence by sentence against the aligned source (research R4)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from philreader.glossary.protected import entry_forms, extract, find_forms, sentence_initial

_POSSESSIVE = re.compile(r"['’]s$")


@lru_cache(maxsize=8)
def _load(path: str, stamp: float) -> list[dict[str, Any]]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or []


def load_confusables(path: Path | str) -> list[dict[str, Any]]:
    path = Path(path)
    return _load(str(path), path.stat().st_mtime) if path.is_file() else []


def is_title_line(text: str) -> bool:
    """A short line in title case with no closing punctuation. Pasted text does not mark its headings."""
    words = re.findall(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", text)
    long = [w for w in words if len(w) > 3]
    return (0 < len(words) <= 15 and not text.rstrip().endswith((".", "?", "!", ":", ";", ","))
            and len(long) > 1 and sum(w[0].isupper() for w in long) * 2 > len(long))


def _matches(forms: list[str], text: str, case_sensitive: bool) -> list[str]:
    """Stand-alone words only: "being" inside "Being-in-the-world" is another term. In a case-sensitive pair a
    sentence-initial word says nothing about its case, so it is ignored."""
    out = []
    for form in forms:
        pattern = re.compile(r"(?<![\w-])" + re.escape(form) + r"(?![\w-])", 0 if case_sensitive else re.IGNORECASE)
        out += [m.group() for m in pattern.finditer(text)
                if not (case_sensitive and sentence_initial(text, m.start()))]
    return out


def _protected_items(text: str, entries: list[dict[str, Any]], uncertain, heading: bool,
                     ordinary: set[str]) -> list[tuple[str, list[str]]]:
    """``(word as the source has it, forms that keep it)``."""
    found = extract(text, entries, uncertain)
    items: list[tuple[str, list[str]]] = []
    taken: list[tuple[int, int]] = []

    def free(span) -> bool:
        return not any(a < span.end and span.start < b for a, b in taken)

    for span in found.glossary_forms:
        owners = [e for e in entries if span.text in entry_forms(e)]
        taken.append((span.start, span.end))
        if owners and all(e.get("kind") == "special_sense" and e.get("entry_id") in ordinary for e in owners):
            continue
        items.append((span.text, [f for e in owners for f in entry_forms(e)]))
    for span in found.hyphenated_coinages:
        if free(span):
            taken.append((span.start, span.end))
            items.append((span.text, [_POSSESSIVE.sub("", span.text)]))
    # A title-case heading says nothing about which of its words are terms.
    for span in [] if heading else found.capitalized_terms:
        if free(span):
            word = _POSSESSIVE.sub("", span.text)
            items.append((word, [word]))
    return items


def check(*, sentences: list[tuple[str, str, list[tuple[int, int]]]], rendered: list[dict[str, Any]],
          entries: list[dict[str, Any]], confusables: list[dict[str, Any]], heading: bool = False,
          ordinary: set[str] | None = None) -> list[dict[str, Any]]:
    """``sentences`` are ``(id, source text, uncertain spans in it)``; ``rendered`` are ``{text, covers}``."""
    ordinary = ordinary or set()
    out: list[dict[str, Any]] = []
    seen: set[tuple] = set()

    def add(rule: str, expected: str, found: str | None, sid: str) -> None:
        key = (expected, found, sid)
        if key not in seen:
            seen.add(key)
            out.append({"rule": rule, "expected": expected, "found": found, "source_sentence_id": sid})

    # Words in an uncertain span are blanked, so no rule can rest on them.
    source = {}
    for sid, text, uncertain in sentences:
        for a, b in uncertain:
            text = text[:a] + " " * (b - a) + text[b:]
        source[sid] = text
    protected = {sid: _protected_items(text, entries, uncertain, heading, ordinary)
                 for sid, text, uncertain in sentences}
    groups = list(confusables) + [{"a": entry_forms(e), "b": e["confusable_with"], "one_way": True}
                                  for e in entries if e.get("confusable_with")]

    # 1. A protected form is missing from every sentence aligned to it.
    for sid, items in protected.items():
        text = " ".join(r["text"] for r in rendered if sid in r["covers"])
        for word, forms in items:
            if not find_forms(forms, text, ignore_case=True):
                add("missing", word, None, sid)

    for r in rendered:
        covered = [sid for sid in r["covers"] if sid in source]
        aligned = " ".join(source[sid] for sid in covered)
        # 3. One side of a confusable group where the aligned source has only the other.
        for group in groups:
            sensitive = bool(group.get("case_sensitive"))
            pairs = [(group["a"], group["b"])]
            if not group.get("one_way"):
                pairs.append((group["b"], group["a"]))
            for have, other in pairs:
                for found in _matches(other, r["text"], sensitive):
                    for sid in covered:
                        expected = _matches(have, source[sid], sensitive)
                        if expected and not _matches(other, aligned, sensitive):
                            add("confusable", expected[0], found, sid)
                            break
        # 2. A form with other capitalization than every aligned source form.
        for sid in covered:
            for word, forms in protected[sid]:
                allowed = set(forms) | {s.text for s in find_forms(forms, aligned, ignore_case=True)}
                for span in find_forms(forms, r["text"], ignore_case=True):
                    lowered = span.text[:1].lower() + span.text[1:]
                    if span.text in allowed or (sentence_initial(r["text"], span.start) and lowered in allowed):
                        continue
                    add("case", word, span.text, sid)
    return out
