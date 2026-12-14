"""Separate footnote markers fused to words (specs/002-source-repair research R4).

A candidate marker is accepted only when a footnote on the same logical page starts with the same
marker. That rule protects real words and numbers ("tit", "1927", "section 12"). Accepted markers are
removed from the body text and recorded (original surface, offset, note); candidates with no matching
note stay in the text and are counted as unlinked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_NOTE_MARKER = re.compile(r"^(\d{1,3}|[*†‡§¶]|iii|ii|iv|i|t|l)(?=[\s.)])")
_DIGITS = re.compile(r"(?<=[^\W\d_]|[.,;:!?)”’\"'])(\d{1,3})(?=\s|$|[.,;:!?])")
_LETTERS = re.compile(r"(?<=[.,;:!?”’)])(iii|ii|iv|i|t|l)(?=\s|$)")
_SYMBOLS = re.compile(r"(?<=\S)([*†‡§¶])(?=\s|$|[.,;:!?])")


@dataclass
class Separation:
    blocks: list[dict[str, Any]]
    markers: list[dict[str, Any]] = field(default_factory=list)
    joins: list[dict[str, Any]] = field(default_factory=list)

    @property
    def unlinked(self) -> int:
        return sum(1 for m in self.markers if not m["linked"])


def note_marker(text: str) -> str | None:
    m = _NOTE_MARKER.match(text.strip())
    return m.group(1) if m else None


def _candidates(text: str) -> list[tuple[int, int, str]]:
    found = []
    for rx in (_DIGITS, _LETTERS, _SYMBOLS):
        for m in rx.finditer(text):
            found.append((m.start(1), m.end(1), m.group(1)))
    found.sort()
    return found


def _page_at(block: dict[str, Any], offset: int) -> int | None:
    page = block.get("page_index")
    for br in sorted(block.get("page_breaks") or [], key=lambda b: b["offset"]):
        if br["offset"] <= offset:
            page = br["page_index"]
    return page


def _shift(items: list[dict[str, Any]], at: int, length: int) -> None:
    for it in items:
        if it.get("offset", -1) > at:
            it["offset"] -= length


def separate(blocks: list[dict[str, Any]], joins: list[dict[str, Any]] | None = None) -> Separation:
    joins = [dict(j) for j in joins or []]
    out = [dict(b, page_breaks=[dict(p) for p in b.get("page_breaks") or []]) for b in blocks]
    notes: dict[int | None, list[dict[str, Any]]] = {}
    for b in out:
        if b["kind"] == "note":
            mk = note_marker(b["text"])
            if mk:
                notes.setdefault(b.get("page_index"), []).append({"marker": mk, "id": b["id"], "used": False})
    markers: list[dict[str, Any]] = []
    for b in out:
        if b["kind"] != "paragraph":
            continue
        removed = 0
        for start, end, marker in _candidates(b["text"]):
            start -= removed
            end -= removed
            page = _page_at(b, start)
            free = next((n for n in notes.get(page, []) if n["marker"] == marker and not n["used"]), None)
            text = b["text"]
            word_start = start
            while word_start > 0 and not text[word_start - 1].isspace():
                word_start -= 1
            entry = {"block_id": b["id"], "page_index": page, "offset": start,
                     "original": text[word_start:end], "marker": marker}
            if free is None:
                markers.append({**entry, "note_block_id": None, "linked": False})
                continue
            free["used"] = True
            b["text"] = text[:start] + text[end:]
            _shift(b["page_breaks"], start, end - start)
            _shift([j for j in joins if j.get("block_id") == b["id"]], start, end - start)
            removed += end - start
            markers.append({**entry, "note_block_id": free["id"], "linked": True})
    return Separation(out, markers, joins)
