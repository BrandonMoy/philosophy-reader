"""Where a cross-reference note points (specs/004 research R10). No model call, no guessing.

``ref_hint`` is ``§N``, a unit title, or a paragraph id (``p12``) of the note's own unit. Anything else, and a
target that does not exist, gives no link."""

from __future__ import annotations

import re

from philreader.db.connection import Database

SECTION = re.compile(r"^§\s*(\d+[a-z]?)\.?$")
PARAGRAPH = re.compile(r"^p(\d+)$")


def _key(title: str) -> str:
    return " ".join(title.split()).rstrip(".").casefold()


def _starts_section(number: str, text: str) -> bool:
    return re.match(rf"\s*§\s*{re.escape(number)}(?![\w])", text) is not None


def resolve(db: Database, unit_id: str, ref_hint: str | None) -> tuple[str, str | None] | None:
    """``(unit_id, block_id or None)`` of the target, or None."""
    hint = (ref_hint or "").strip()
    if not hint:
        return None
    paragraph = PARAGRAPH.match(hint)
    if paragraph:
        row = db.one("SELECT id FROM blocks WHERE reading_unit_id = ? AND seq = ?",
                     (unit_id, int(paragraph[1]) - 1))
        return None if row is None else (unit_id, row["id"])
    # The note's own boundary set first, then the rest of the book, so a unit confirmed later is found too.
    units = db.all(
        """SELECT u.id, u.title FROM reading_units u JOIN reading_units own ON own.id = ?
           WHERE u.document_id = own.document_id
           ORDER BY u.boundary_set_id <> own.boundary_set_id, u.boundary_set_id DESC, u.seq""", (unit_id,))
    section = SECTION.match(hint)
    if section:
        number = section[1]
        for u in units:
            if _starts_section(number, u["title"]):
                return u["id"], None
        for u in units:
            for b in db.all("SELECT id, text FROM blocks WHERE reading_unit_id = ? ORDER BY seq", (u["id"],)):
                if _starts_section(number, b["text"]):
                    return u["id"], b["id"]
        return None
    for u in units:
        if _key(u["title"]) == _key(hint):
            return u["id"], None
    return None
