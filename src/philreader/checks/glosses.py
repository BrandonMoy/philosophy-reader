"""Missing glosses (specs/003 research R2, R3). Nothing is looked for in the rendering text except that a
foreign word was kept: a gloss is data, attached to the word, never a parenthetical."""

from __future__ import annotations

from typing import Any

from philreader.glossary.protected import find_forms


def _has(word: str, text: str) -> bool:
    return bool(find_forms([word], text, ignore_case=True))


def entries_in(sentences: list[tuple[str, str]], entries: list[dict[str, Any]]) -> list[tuple[dict, str, str]]:
    """``(entry, word as found, sentence id)`` for each entry the row contains, at its first occurrence.
    A term found only inside a longer term does not count."""
    by_form: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        for form in e.get("surface_forms") or [e["term"]]:
            by_form.setdefault(form, []).append(e)
    out, seen = [], set()
    for sid, text in sentences:
        for span in find_forms(by_form, text):
            for e in by_form[span.text]:
                if e["entry_id"] not in seen:
                    seen.add(e["entry_id"])
                    out.append((e, span.text, sid))
    return out


def check(*, sentences: list[tuple[str, str]], rendering: str, entries: list[dict[str, Any]], attached: set[str],
          annotations: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """``attached`` is the ids of the entries the version has a term occurrence for."""
    glossed = [a["word"] for a in annotations if a["kind"] == "gloss"]
    declared = {a["word"].casefold() for a in annotations if a["kind"] == "not_foreign"}
    ordinary = {a["entry_id"] for a in annotations if a["kind"] == "ordinary_sense"}
    read = [a["word"] for a in annotations if a["kind"] == "reading"]
    missing: list[dict[str, Any]] = []
    unglossed: list[str] = []
    used_ordinary: list[str] = []
    present = entries_in(sentences, entries)
    for e, word, sid in present:
        if e.get("kind") == "special_sense" and e["entry_id"] in ordinary:
            used_ordinary.append(e["entry_id"])
        elif not (e.get("gloss") or "").strip():
            unglossed.append(e["entry_id"])
        elif e["entry_id"] not in attached:
            missing.append({"word": word, "entry_id": e["entry_id"], "source_sentence_id": sid})

    entry_words = [word for _, word, _ in present]
    not_foreign: list[str] = []
    for c in candidates:
        word = c["word"]
        if any(_has(word, w) for w in entry_words) or any(_has(word, r) or r in word for r in read):
            continue
        if word.casefold() in declared:
            not_foreign.append(word)
        elif not (_has(word, rendering) and any(_has(word, g) for g in glossed)):
            missing.append({"word": word, "source_sentence_id": c["source_sentence_id"]})
    return {"missing_glosses": missing, "unglossed_entries": unglossed, "ordinary_sense": used_ordinary,
            "not_foreign": not_foreign}


def first_per_paragraph(glosses: list[dict[str, Any]], seen: set[str]) -> list[dict[str, Any]]:
    """Display rule: each term or word is glossed once per paragraph. ``seen`` carries over the paragraph's rows."""
    out = []
    for g in glosses:
        if g["key"] not in seen:
            seen.add(g["key"])
            out.append(g)
    return out
