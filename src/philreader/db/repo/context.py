"""Context layers and book maps, both append-only (specs/004 data-model.md). The newest row is the one shown."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, new_id, now_iso


def _layer(row) -> dict[str, Any]:
    return {**dict(row), "drawn_unit_ids": loads(row["drawn_unit_ids"], [])}


def insert_layer(db: Database, *, reading_unit_id: str, first_source_sentence_id: str,
                 last_source_sentence_id: str, level: str, text: str, model: str, prompt_version: str,
                 input_hash: str, source_text_sha256: str, drawn_unit_ids: list[str], provenance_call_id: str,
                 book_map_id: str | None = None) -> dict[str, Any]:
    layer_id = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO context_layers (id, reading_unit_id, first_source_sentence_id, last_source_sentence_id,
                   level, text, model, prompt_version, input_hash, source_text_sha256, drawn_unit_ids, book_map_id,
                   provenance_call_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (layer_id, reading_unit_id, first_source_sentence_id, last_source_sentence_id, level, text, model,
             prompt_version, input_hash, source_text_sha256, dumps(drawn_unit_ids), book_map_id,
             provenance_call_id, now_iso()))
    return _layer(db.one("SELECT * FROM context_layers WHERE id = ?", (layer_id,)))


def latest_layer(db: Database, level: str, first_id: str, last_id: str) -> dict[str, Any] | None:
    row = db.one("""SELECT * FROM context_layers WHERE level = ? AND first_source_sentence_id = ?
                    AND last_source_sentence_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1""",
                 (level, first_id, last_id))
    return None if row is None else _layer(row)


def layers_for_unit(db: Database, unit_id: str) -> list[dict[str, Any]]:
    """The newest layer per (level, first sentence, last sentence)."""
    newest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in db.all("SELECT * FROM context_layers WHERE reading_unit_id = ? ORDER BY created_at, rowid",
                      (unit_id,)):
        newest[(row["level"], row["first_source_sentence_id"], row["last_source_sentence_id"])] = _layer(row)
    return list(newest.values())


def latest_book_map(db: Database, document_id: str) -> dict[str, Any] | None:
    row = db.one("SELECT * FROM book_maps WHERE document_id = ? ORDER BY version DESC LIMIT 1", (document_id,))
    return None if row is None else {**dict(row), "built_from_unit_ids": loads(row["built_from_unit_ids"], [])}


def insert_book_map(db: Database, *, document_id: str, built_from_unit_ids: list[str], text: str,
                    contents_survey: str | None = None, survey_call_id: str | None = None) -> dict[str, Any]:
    with db.tx() as conn:
        previous = latest_book_map(db, document_id)
        conn.execute(
            """INSERT INTO book_maps (id, document_id, version, built_from_unit_ids, text, contents_survey,
                   survey_call_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (new_id(), document_id, (previous["version"] if previous else 0) + 1, dumps(built_from_unit_ids), text,
             contents_survey, survey_call_id, now_iso()))
    return latest_book_map(db, document_id)
