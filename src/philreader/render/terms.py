"""Glossary term matching and source-offset resolution (FR-011, FR-016; validator rules 5-6)."""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Any

log = logging.getLogger("philreader.render")
MAX_GLOSS = 200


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


def check_required_terms(ctx, glossary: dict[str, dict[str, Any]], resolved: list[dict[str, Any]],
                         ordinary: frozenset[str] = frozenset()) -> list[str]:
    """Rule 6: a user-edited entry whose surface form occurs in the chunk must appear in its
    ``rendered_as`` form in the rendering (FR-011, SC-004)."""
    errors = []
    chunk_text = ctx.text
    rendering = " ".join(s["text"] for s in resolved)
    for lab, e in glossary.items():
        if e.get("origin") != "user":
            continue
        if e.get("kind") == "special_sense" and lab in ordinary:
            continue  # declared as used in its ordinary sense (specs/003 research R3)
        if any(surface_form_occurs(f, chunk_text) for f in e.get("surface_forms") or [e["term"]]):
            if e["rendered_as"] not in rendering:
                errors.append(f"{ctx.label}: the reader's (user-edited) glossary entry {lab} \"{e['term']}\" must be "
                              f"rendered as \"{e['rendered_as']}\", which does not appear in the rendering")
    return errors


# --- annotations (specs/003): what the model says about a rendering, beyond sentences and terms --------------

# output array -> (annotation kind, the field holding its text)
ANNOTATION_FIELDS = {"glosses": ("gloss", "gloss"), "readings": ("reading", "read_as")}


def _place(ctx, item: Any, field_name: str, resolved: list[dict[str, Any]],
           rid_index: dict[str, int]) -> tuple[str, dict[str, Any] | None, str | None]:
    """``(problem, annotation fields, source sentence id)``; the problem is empty when the item resolves."""
    if not isinstance(item, dict):
        return "not an object", None, None
    by_label = {s.label: s for s in ctx.sentences}
    src = by_label.get(str(item.get("source_sentence")))
    sid = src.id if src else None
    rid = str(item.get("rendered_sentence", ""))
    source, rendered, text = item.get("source"), item.get("rendered"), item.get(field_name)
    if src is None:
        return "unknown source sentence", None, sid
    if not isinstance(source, str) or not source or source not in ctx.sentence_text(src):
        return "the source text is not in the source sentence", None, sid
    if rid not in rid_index or src.id not in resolved[rid_index[rid]]["covers"]:
        return "the rendered sentence does not restate that source sentence", None, sid
    r_text = resolved[rid_index[rid]]["text"]
    if not isinstance(rendered, str) or not rendered or rendered not in r_text:
        return "the rendered text is not in the rendered sentence", None, sid
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > MAX_GLOSS:
        return f"'{field_name}' is empty or longer than {MAX_GLOSS} characters", None, sid
    start = r_text.index(rendered)
    return "", {"source_sentence_id": src.id, "sentence_index": rid_index[rid], "r_start": start,
                "r_end": start + len(rendered), "word": source, "gloss": text.strip()}, sid


def resolve_annotations(ctx, glossary: dict[str, dict[str, Any]], output: dict[str, Any],
                        resolved: list[dict[str, Any]],
                        rid_index: dict[str, int]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(annotations, unplaced readings)``. Nothing here can fail alignment: what does not resolve is dropped
    and logged, and a dropped reading is returned so the reading check can flag it."""
    out: list[dict[str, Any]] = []
    unplaced: list[dict[str, Any]] = []

    def array(name: str) -> list[Any]:
        value = output.get(name)
        return value if isinstance(value, list) else []

    for name, (kind, field_name) in ANNOTATION_FIELDS.items():
        for n, item in enumerate(array(name)):
            problem, fields, sid = _place(ctx, item, field_name, resolved, rid_index)
            if fields is not None:
                out.append({"kind": kind, **fields})
                continue
            log.info("%s: dropped %s #%d: %s", ctx.label, kind, n + 1, problem)
            if kind == "reading" and isinstance(item, dict) and isinstance(item.get("source"), str):
                unplaced.append({"source": item["source"][:MAX_GLOSS], "source_sentence_id": sid})
    for lab in array("ordinary_sense"):
        entry = glossary.get(str(lab))
        if entry is None:
            log.info("%s: dropped ordinary_sense for unknown entry %r", ctx.label, lab)
            continue
        out.append({"kind": "ordinary_sense", "entry_id": entry["entry_id"], "entry_version_id": entry["version_id"]})
    for word in array("not_foreign"):
        if isinstance(word, str) and word.strip() and len(word) <= MAX_GLOSS:
            out.append({"kind": "not_foreign", "word": word.strip()})
    return out, unplaced


# --- notes and the paragraph role (specs/004): interpretation, anchored to the source only ------------------

NOTE_KINDS = ("term_sense", "scare_quotes", "ambiguity", "etymology", "cross_reference")
MAX_NOTE = 300
MAX_REF_HINT = 100
MAX_ROLE = 400


def _note(ctx, item: Any) -> tuple[str, dict[str, Any] | None]:
    if not isinstance(item, dict):
        return "not an object", None
    kind, source, text = item.get("kind"), item.get("source"), item.get("text")
    src = next((s for s in ctx.sentences if s.label == str(item.get("source_sentence"))), None)
    if kind not in NOTE_KINDS:
        return "unknown kind", None
    if src is None:
        return "the source sentence is not in this chunk", None
    if not isinstance(source, str) or not source or source not in ctx.sentence_text(src):
        return "the source text is not in the source sentence", None
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > MAX_NOTE:
        return f"'text' is empty or longer than {MAX_NOTE} characters", None
    at = src.start + ctx.sentence_text(src).index(source)
    start, end = ctx.original_span(at, at + len(source))
    if end <= start:
        return "the words are not in the original text", None
    hint = item.get("ref_hint")
    hint = hint.strip() if isinstance(hint, str) else ""
    keep = kind == "cross_reference" and 0 < len(hint) <= MAX_REF_HINT
    return "", {"kind": kind, "source_sentence_id": src.id, "char_start": start, "char_end": end,
                "text": text.strip(), "disputed": item.get("disputed") is True, "ref_hint": hint if keep else None}


def resolve_notes(ctx, output: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """``(notes, number dropped)``. A note that does not resolve is dropped and logged; it never fails
    alignment (specs/004 research R2). Offsets are block offsets in the original text."""
    raw = output.get("notes")
    notes, dropped = [], 0
    for n, item in enumerate(raw if isinstance(raw, list) else []):
        problem, note = _note(ctx, item)
        if note is None:
            dropped += 1
            log.info("%s: dropped note #%d: %s", ctx.label, n + 1, problem)
        else:
            notes.append(note)
    return notes, dropped


def paragraph_role(output: dict[str, Any]) -> str | None:
    """None when the output has no role field at all (made before spec 004)."""
    role = output.get("role_in_paragraph")
    return role.strip()[:MAX_ROLE] if isinstance(role, str) else None
