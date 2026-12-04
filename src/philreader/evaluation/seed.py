"""Seeded flaws with known answers, for checking the judges without a human (research R15.3).

A model proposes one localized, typed edit to a validated baseline rendering. The app applies
the edit itself, and deterministic checks confirm the change really is a flaw of its type, so
the correct verdict is known by construction. Edits that fail their check are discarded.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from philreader.evaluation.judges import FLAW_TYPES
from philreader.evaluation.signals import count_cue

EXAMPLE_CUES = ["for example", "for instance", "such as", "e.g.", "as when", "as a", "as an", "like a", "like an",
                "imagine", "consider", "take the case", "just as", "much as", "say,"]

EDIT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["type", "rendered_sentence", "original_span", "replacement"],
    "properties": {
        "type": {"type": "string", "enum": FLAW_TYPES},
        "rendered_sentence": {"type": "string"},
        "original_span": {"type": "string"},
        "replacement": {"type": "string"},
    },
}


class EditError(ValueError):
    pass


def apply_edit(sentences: list[dict[str, Any]], edit: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a copy of ``sentences`` with exactly one span of one sentence replaced."""
    out = copy.deepcopy(sentences)
    target = next((s for s in out if s["id"] == edit.get("rendered_sentence")), None)
    if target is None:
        raise EditError(f"no rendered sentence {edit.get('rendered_sentence')!r}")
    orig, repl = edit.get("original_span") or "", edit.get("replacement", "")
    if not orig:
        raise EditError("empty original span")
    if orig == repl:
        raise EditError("the edit changes nothing")
    n = target["text"].count(orig)
    if n != 1:
        raise EditError(f"original span occurs {n} times in the sentence (must be exactly once)")
    new = target["text"].replace(orig, repl, 1)
    new = re.sub(r"\s{2,}", " ", new).strip()
    if not new:
        raise EditError("the edit empties the sentence")
    target["text"] = new
    return out


def _cue_total(cues: list[str], text: str) -> int:
    return sum(count_cue(c, text) for c in cues)


def _insertion(orig: str, repl: str) -> str | None:
    """If ``repl`` is ``orig`` with one contiguous insertion, return the inserted text."""
    if len(repl) <= len(orig):
        return None
    for k in range(len(orig) + 1):
        if repl.startswith(orig[:k]) and repl.endswith(orig[k:]):
            return repl[k:len(repl) - (len(orig) - k)]
    return None


def check_edit(sentences: list[dict[str, Any]], edit: dict[str, Any], glossary: list[dict[str, Any]],
               hedges: list[str], negations: list[str]) -> tuple[bool, str]:
    """Deterministically confirm that the edit is a real flaw of its declared type."""
    t = edit.get("type")
    if t not in FLAW_TYPES:
        return False, f"unknown flaw type {t!r}"
    try:
        edited = apply_edit(sentences, edit)
    except EditError as exc:
        return False, str(exc)
    before = next(s["text"] for s in sentences if s["id"] == edit["rendered_sentence"])
    after = next(s["text"] for s in edited if s["id"] == edit["rendered_sentence"])
    orig, repl = edit["original_span"], edit.get("replacement", "")
    if t == "dropped_hedge":
        ok = _cue_total(hedges, after) < _cue_total(hedges, before)
        return ok, "" if ok else "no hedge cue was removed"
    if t == "dropped_negation":
        ok = _cue_total(negations, after) < _cue_total(negations, before)
        return ok, "" if ok else "no negation was removed"
    if t == "strengthened_modal":
        ok = bool(repl.strip()) and _cue_total(hedges, orig) > 0 and _cue_total(hedges, repl) == 0
        return ok, "" if ok else "the edit does not replace a hedged/modal form with an unhedged one"
    if t == "weakened_claim":
        ok = _cue_total(hedges, after) > _cue_total(hedges, before)
        return ok, "" if ok else "no hedge or qualifier was added"
    if t == "omitted_clause":
        ok = not repl.strip() and len(orig.split()) >= 3
        return ok, "" if ok else "an omitted clause must delete at least three words and insert nothing"
    if t in ("added_claim", "added_example"):
        inserted = _insertion(orig, repl)
        if inserted is None or len(inserted.split()) < 3:
            return False, "the edit must only insert text (at least three words)"
        has_example = _cue_total(EXAMPLE_CUES, inserted) > 0
        if t == "added_example" and not has_example:
            return False, "the inserted text contains no example or analogy"
        if t == "added_claim" and has_example:
            return False, "the inserted text is an example, not a claim"
        return True, ""
    if t == "term_replaced":
        forms = [g["rendered_as"] for g in glossary if g["rendered_as"] in orig]
        ok = bool(forms) and all(f not in repl for f in forms) and any(f not in after or after.count(f) < before.count(f)
                                                                         for f in forms)
        return ok, "" if ok else "the edit does not replace a glossary term"
    return False, "unhandled type"


# --- generation (live, metered) ---------------------------------------------------------------

SEED_SYSTEM = """You help test automatic graders of plain-English renderings of philosophy.
Given a source passage and a faithful rendering of it, propose ONE small, localized edit to ONE rendered sentence that
introduces exactly one flaw of the requested type. Copy original_span exactly from that rendered sentence (it must occur
there exactly once); replacement is the text that takes its place (empty to delete). Change nothing else.
Types: dropped_hedge (remove a hedge such as "perhaps", "may", "in a certain sense"); dropped_negation (remove a
negation); strengthened_modal (turn a hedged or modal claim into a flat one, e.g. "may be" -> "is"); weakened_claim
(add a hedge or qualifier the source does not have); omitted_clause (delete a clause of at least three words);
added_claim (insert a claim the source does not make); added_example (insert an example or analogy, e.g. "as a stone
is"); term_replaced (replace a glossary term with an everyday word)."""


def build_seed_request(*, model: str, family: str, passage_item: dict[str, Any], flaw_type: str,
                       profile_id: str, profile_version: str):
    from philreader.render.client import ModelRequest

    src = "\n".join(f"{s['text']}" for s in passage_item["source"])
    ren = "\n".join(f"[{r['id']}] {r['text']}" for r in passage_item["rendering"])
    gl = "\n".join(f"- {g['term']} (rendered as \"{g['rendered_as']}\")" for g in passage_item.get("glossary", []))
    text = (f"<source>\n{src}\n</source>\n\n<rendering>\n{ren}\n</rendering>\n\n<glossary>\n{gl or '(none)'}\n"
            f"</glossary>\n\nRequested flaw type: {flaw_type}")
    return ModelRequest(
        purpose="eval_seed", model_family=family, model_resolved=model, prompt_id="seed", prompt_version="1.0.0",
        profile_id=profile_id, profile_version=profile_version,
        params={"effort": "low", "max_tokens": 4000, "fallbacks": "none", "flaw_type": flaw_type},
        system=SEED_SYSTEM, messages=[{"role": "user", "content": [{"type": "text", "text": text}]}],
        output_schema=EDIT_SCHEMA, input_hashes={"passage": passage_item["id"]},
        meta={"kind": "eval_seed", "label": f"{passage_item['id']}:{flaw_type}"})


def write_seeded(directory: Path, item: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{item['id']}.json"
    path.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_seeded(directory: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(directory).glob("*.json"))]
