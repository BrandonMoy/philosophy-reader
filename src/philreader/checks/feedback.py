"""The quality record, the flags derived from it, and the retry feedback (specs/003 data-model.md)."""

from __future__ import annotations

from typing import Any

FLAG_ORDER = ("too_close", "missing_gloss", "term_changed", "unmarked_reading", "unverified")


def quality_record(**values: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "overlap": None, "overlap_threshold": 0.70, "waiver": None, "length_ratio": None, "copied": [],
        "missing_glosses": [], "violations": [], "ordinary_sense": [], "not_foreign": [], "flags": [],
        "covers_uncertain": False, "unreported_reading": [], "unglossed_entries": [], "retried": False,
        "dropped_notes": 0,
        "inputs": {}}
    record.update(values)
    return record


def flags_for(quality: dict[str, Any]) -> list[str]:
    flags = []
    overlap = quality.get("overlap")
    if overlap is not None and overlap > quality["overlap_threshold"]:
        flags.append("too_close")
    if quality.get("missing_glosses"):
        flags.append("missing_gloss")
    if quality.get("violations"):
        flags.append("term_changed")
    if quality.get("unreported_reading"):
        flags.append("unmarked_reading")
    return flags


def problem_lines(quality: dict[str, Any], labels: dict[str, str] | None = None) -> list[str]:
    """One plain line per failure, naming sentences by their prompt labels (never by database ids, so an
    identical retry is an identical request)."""
    labels = labels or {}

    def where(item: dict[str, Any]) -> str:
        label = labels.get(item.get("source_sentence_id"))
        return f" (source sentence {label})" if label else ""

    lines: list[str] = []
    flags = flags_for(quality)
    if "too_close" in flags:
        line = (f"Too close to the source: {quality['overlap']:.2f} of the rendering's three-word sequences are "
                f"copied from the source paragraph (at most {quality['overlap_threshold']:.2f} is accepted). "
                f"Restate the sentences in your own plain syntax.")
        copied = quality.get("copied") or []
        if copied:
            line += " Copied phrases: " + "; ".join(f"\"{c}\"" for c in copied) + "."
        lines.append(line)
    for m in quality.get("missing_glosses") or []:
        if m.get("entry_id"):
            lines.append(f"Missing gloss: the glossary term \"{m['word']}\" must be kept and listed under "
                         f"\"terms\"{where(m)}.")
        else:
            lines.append(f"Missing gloss: keep \"{m['word']}\"{where(m)} and gloss it under \"glosses\", or list it "
                         f"under \"not_foreign\" if it is ordinary English here. If it is damaged text that you read "
                         f"as something else, report it under \"readings\".")
    for v in quality.get("violations") or []:
        if v["rule"] == "missing":
            lines.append(f"Term changed: \"{v['expected']}\"{where(v)} is missing from the rendered sentences that "
                         f"restate it. Keep it exactly as written.")
        else:
            lines.append(f"Term changed: expected \"{v['expected']}\" but found \"{v['found']}\"{where(v)}. Use the "
                         f"source's term with its spelling and capitalization.")
    for u in quality.get("unreported_reading") or []:
        lines.append(f"Unmarked reading: the source has \"{u['source']}\"{where(u)}. Either keep it as it is, or "
                     f"report under \"readings\" what you read it as, with exact substrings.")
    return lines
