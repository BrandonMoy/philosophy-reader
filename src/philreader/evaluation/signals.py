"""Cheap deterministic signals reported next to the judges' verdicts (research R15.2).

They never decide on their own (cue matching misses rewordings such as "in a certain sense" ->
"in some way"); a passage where a signal fires but both judges pass is flagged for review.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any


@lru_cache(maxsize=2048)
def _cue_re(cue: str) -> re.Pattern:
    # Cues like "n't" attach to words; others match on word boundaries.
    if cue.startswith("n'"):
        return re.compile(re.escape(cue), re.IGNORECASE)
    return re.compile(r"(?<!\w)" + re.escape(cue) + r"(?!\w)", re.IGNORECASE)


def count_cue(cue: str, text: str) -> int:
    return len(_cue_re(cue).findall(text))


def cues_in(cues: list[str], text: str) -> list[str]:
    return [c for c in cues if count_cue(c, text)]


def cue_misses(source: list[dict[str, Any]], rendering: list[dict[str, Any]], hedges: list[str],
               negations: list[str]) -> list[dict[str, Any]]:
    """Hedge cues (each one) and negation (as a group) present in a source sentence but absent from
    every rendered sentence aligned to it."""
    misses = []
    for s in source:
        aligned = " ".join(r["text"] for r in rendering if s["id"] in r["covers"])
        for cue in cues_in(hedges, s["text"]):
            if not count_cue(cue, aligned):
                misses.append({"source_sentence": s["id"], "kind": "hedge", "cue": cue})
        neg = cues_in(negations, s["text"])
        if neg and not cues_in(negations, aligned):
            misses.append({"source_sentence": s["id"], "kind": "negation", "cue": neg[0]})
    return misses


def compute_signals(source: list[dict[str, Any]], rendering: list[dict[str, Any]], glossary: list[dict[str, Any]],
                    hedges: list[str], negations: list[str], *, alignment_valid: bool) -> dict[str, Any]:
    source_text = " ".join(s["text"] for s in source)
    rendering_text = " ".join(r["text"] for r in rendering)
    relevant = [g for g in glossary
                if any(re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", source_text) for f in g["surface_forms"])]
    missing = [g["term"] for g in relevant if g["rendered_as"] not in rendering_text]
    return {
        "cue_misses": cue_misses(source, rendering, hedges, negations),
        "glossary_missing": missing,
        "glossary_retention": (1 - len(missing) / len(relevant)) if relevant else 1.0,
        "alignment_valid": alignment_valid,
    }


def flag_passage(signals: dict[str, Any], *, judges_clean: bool) -> list[str]:
    """Reasons to flag a passage the judges both passed."""
    if not judges_clean:
        return []
    reasons = []
    if signals.get("cue_misses"):
        reasons.append("cue_check_fired_but_judges_passed")
    if signals.get("glossary_missing"):
        reasons.append("glossary_term_missing_but_judges_passed")
    if not signals.get("alignment_valid", True):
        reasons.append("alignment_invalid_but_judges_passed")
    return reasons
