"""Glossary term matching and source-offset resolution (FR-011, FR-016; validator rules 5-6)."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any


@lru_cache(maxsize=4096)
def _form_re(form: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(form) + r"(?!\w)")


def surface_form_occurs(form: str, text: str) -> bool:
    """Exact spelling, on word boundaries."""
    return bool(form) and _form_re(form).search(text) is not None


def find_surface_forms(forms: list[str], text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for form in sorted(set(forms), key=len, reverse=True):
        for m in _form_re(form).finditer(text):
            if not any(s < m.end() and m.start() < e for s, e in spans):
                spans.append((m.start(), m.end()))
    return sorted(spans)


def select_relevant(entries: list[dict[str, Any]], texts: list[str]) -> list[dict[str, Any]]:
    """Entries whose surface forms occur in the chunk(s) or the preceding paragraphs."""
    return [e for e in entries
            if any(surface_form_occurs(f, t) for f in (e.get("surface_forms") or [e["term"]]) for t in texts)]


def resolve_terms(ctx, glossary: dict[str, dict[str, Any]], raw_terms: list[Any], resolved: list[dict[str, Any]],
                  rid_index: dict[str, int]) -> tuple[list[str], list[dict[str, Any]]]:
    """Rule 5: every occurrence names a supplied entry; its rendered string occurs in the named rendered
    sentence; its source string occurs exactly (code points) in the named source sentence, which the
    rendered sentence covers. Returns errors and occurrences with resolved offsets."""
    errors: list[str] = []
    out: list[dict[str, Any]] = []
    by_label = {s.label: s for s in ctx.sentences}
    label = ctx.label
    if not isinstance(raw_terms, list):
        return [f"{label}: 'terms' is not a list"], []
    used: dict[tuple[int, str], list[tuple[int, int]]] = {}
    for n, t in enumerate(raw_terms):
        where = f"{label} term #{n + 1}"
        if not isinstance(t, dict):
            errors.append(f"{where}: not an object")
            continue
        entry = glossary.get(str(t.get("entry")))
        if entry is None:
            errors.append(f"{where}: {t.get('entry')} is not a supplied glossary entry")
            continue
        rid = str(t.get("rendered_sentence", ""))
        if rid not in rid_index:
            errors.append(f"{where}: rendered sentence {rid} does not exist")
            continue
        r_text = resolved[rid_index[rid]]["text"]
        rendered = t.get("rendered")
        if not isinstance(rendered, str) or not rendered:
            errors.append(f"{where}: 'rendered' is empty")
            continue
        r_spans = [(m.start(), m.end()) for m in re.finditer(re.escape(rendered), r_text)]
        taken = used.setdefault((rid_index[rid], "r"), [])
        r_free = [sp for sp in r_spans if sp not in taken]
        if not r_spans:
            errors.append(f"{where}: \"{rendered}\" does not occur in rendered sentence {rid}")
            continue
        src = by_label.get(str(t.get("source_sentence")))
        if src is None:
            errors.append(f"{where}: source sentence {t.get('source_sentence')} is not in this chunk")
            continue
        if src.id not in resolved[rid_index[rid]]["covers"]:
            errors.append(f"{where}: source sentence {src.label} is not aligned to rendered sentence {rid}")
            continue
        source = t.get("source")
        s_text = ctx.block_text[src.start:src.end]
        if not isinstance(source, str) or not source:
            errors.append(f"{where}: 'source' is empty")
            continue
        s_spans = [(m.start(), m.end()) for m in re.finditer(re.escape(source), s_text)]
        if not s_spans:
            errors.append(f"{where}: \"{source}\" does not occur exactly in source sentence {src.label}")
            continue
        s_taken = used.setdefault((rid_index[rid], "s" + src.id), [])
        s_free = [sp for sp in s_spans if sp not in s_taken]
        r_span = (r_free or r_spans)[0]
        s_span = (s_free or s_spans)[0]
        taken.append(r_span)
        s_taken.append(s_span)
        s_start, s_end = ctx.original_span(src.start + s_span[0], src.start + s_span[1])
        out.append({
            "entry_id": entry["entry_id"], "entry_version_id": entry["version_id"],
            "sentence_index": rid_index[rid], "r_start": r_span[0], "r_end": r_span[1],
            "source_sentence_id": src.id, "s_start": s_start, "s_end": s_end,
        })
    return errors, out


def check_required_terms(ctx, glossary: dict[str, dict[str, Any]], resolved: list[dict[str, Any]]) -> list[str]:
    """Rule 6: a user-edited entry whose surface form occurs in the chunk must appear in its
    ``rendered_as`` form in the rendering (FR-011, SC-004)."""
    errors = []
    chunk_text = ctx.text
    rendering = " ".join(s["text"] for s in resolved)
    for lab, e in glossary.items():
        if e.get("origin") != "user":
            continue
        if any(surface_form_occurs(f, chunk_text) for f in e.get("surface_forms") or [e["term"]]):
            if e["rendered_as"] not in rendering:
                errors.append(f"{ctx.label}: the reader's (user-edited) glossary entry {lab} \"{e['term']}\" must be "
                              f"rendered as \"{e['rendered_as']}\", which does not appear in the rendering")
    return errors
