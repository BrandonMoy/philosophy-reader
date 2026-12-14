"""Reading units, blocks, source sentences, and locators (all immutable)."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, new_id


def insert_unit(db: Database, *, document_id: str, boundary_set_id: str, seq: int, title: str,
                text_sha256: str, parent_id: str | None = None, level: int = 1, unit_id: str | None = None) -> str:
    uid = unit_id or new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO reading_units (id, document_id, boundary_set_id, parent_id, seq, title, level,
                   text_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (uid, document_id, boundary_set_id, parent_id, seq, title, level, text_sha256),
        )
    return uid


def get_unit(db: Database, unit_id: str):
    return db.one("SELECT * FROM reading_units WHERE id = ?", (unit_id,))


def units_for_set(db: Database, boundary_set_id: str):
    return db.all("SELECT * FROM reading_units WHERE boundary_set_id = ? ORDER BY seq", (boundary_set_id,))


def insert_block(db: Database, *, reading_unit_id: str, seq: int, kind: str, text: str, text_sha256: str,
                 word_count: int, extracted_block_id: str | None = None) -> str:
    bid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO blocks (id, reading_unit_id, extracted_block_id, seq, kind, text, text_sha256,
                   word_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (bid, reading_unit_id, extracted_block_id, seq, kind, text, text_sha256, word_count),
        )
    return bid


def blocks_for_unit(db: Database, unit_id: str):
    return db.all("SELECT * FROM blocks WHERE reading_unit_id = ? ORDER BY seq", (unit_id,))


def get_block(db: Database, block_id: str):
    return db.one("SELECT * FROM blocks WHERE id = ?", (block_id,))


def insert_sentences(db: Database, block_id: str, block_seq: int, spans: list[tuple[int, int]]) -> list[str]:
    ids = []
    with db.tx() as conn:
        for seq, (start, end) in enumerate(spans):
            sid = new_id()
            conn.execute(
                """INSERT INTO source_sentences (id, block_id, seq, start, "end", label)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (sid, block_id, seq, start, end, sentence_label(block_seq, seq)),
            )
            ids.append(sid)
    return ids


def sentence_label(block_seq: int, sentence_seq: int) -> str:
    """Stable prompt id: ``s<block>.<sentence>`` with 1-based numbers."""
    return f"s{block_seq + 1}.{sentence_seq + 1}"


def block_label(block_seq: int) -> str:
    return f"p{block_seq + 1}"


def sentences_for_block(db: Database, block_id: str):
    return db.all('SELECT * FROM source_sentences WHERE block_id = ? ORDER BY seq', (block_id,))


def sentences_for_unit(db: Database, unit_id: str):
    return db.all(
        """SELECT s.*, b.seq AS block_seq FROM source_sentences s JOIN blocks b ON b.id = s.block_id
           WHERE b.reading_unit_id = ? ORDER BY b.seq, s.seq""",
        (unit_id,),
    )


def insert_locators(db: Database, block_id: str, locators: list[dict[str, Any]]) -> None:
    with db.tx() as conn:
        for loc in locators:
            conn.execute(
                "INSERT INTO locators (id, block_id, offset, scheme, page_id, display) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id(), block_id, loc["offset"], loc.get("scheme", "page"), loc.get("page_id"), loc["display"]),
            )


def locators_for_unit(db: Database, unit_id: str):
    return db.all(
        """SELECT l.*, p.file_index FROM locators l JOIN blocks b ON b.id = l.block_id
           LEFT JOIN pages p ON p.id = l.page_id
           WHERE b.reading_unit_id = ? ORDER BY b.seq, l.offset""",
        (unit_id,),
    )


def insert_footnote_ref(db: Database, *, block_id: str, offset: int, marker: str, note_block_id: str | None) -> str:
    rid = new_id()
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO footnote_refs (id, block_id, offset, marker, note_block_id, linked) VALUES (?, ?, ?, ?, ?, ?)",
            (rid, block_id, offset, marker, note_block_id, 1 if note_block_id else 0))
    return rid


def insert_margin_locator(db: Database, *, block_id: str, offset: int, page_id: str, display: str) -> str:
    rid = new_id()
    with db.tx() as conn:
        conn.execute("INSERT INTO margin_locators (id, block_id, offset, page_id, display) VALUES (?, ?, ?, ?, ?)",
                     (rid, block_id, offset, page_id, display))
    return rid


def margin_locators_for_block(db: Database, block_id: str) -> list[dict]:
    return [dict(r) for r in db.all("SELECT * FROM margin_locators WHERE block_id = ? ORDER BY offset", (block_id,))]


def footnote_refs_for_block(db: Database, block_id: str) -> list[dict]:
    return [dict(r) for r in db.all("SELECT * FROM footnote_refs WHERE block_id = ? ORDER BY offset", (block_id,))]
