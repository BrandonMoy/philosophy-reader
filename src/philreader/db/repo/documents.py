"""Documents, extraction records, extracted blocks, pages, boundary sets."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, new_id, now_iso


def insert_document(db: Database, *, title: str, kind: str, original_sha256: str,
                    original_path: str | None, page_numbering: str, profile_id: str) -> str:
    doc_id = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO documents (id, title, kind, original_sha256, original_path, page_numbering,
                   imported_at, profile_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (doc_id, title, kind, original_sha256, original_path, page_numbering, now_iso(), profile_id),
        )
    return doc_id


def get_document(db: Database, doc_id: str):
    return db.one("SELECT * FROM documents WHERE id = ?", (doc_id,))


def find_by_sha(db: Database, sha: str):
    return db.one("SELECT * FROM documents WHERE original_sha256 = ?", (sha,))


def list_documents(db: Database):
    return db.all("SELECT * FROM documents ORDER BY imported_at DESC, id DESC")


# Children before parents. Each statement narrows by the document through subqueries over rows
# that are deleted later, so the order matters. model_calls are deliberately absent (Principle IV).
_U = "SELECT id FROM reading_units WHERE document_id = :d"
_B = f"SELECT id FROM blocks WHERE reading_unit_id IN ({_U})"
_C = f"SELECT id FROM chunks WHERE block_id IN ({_B})"
_RV = f"SELECT id FROM rendering_versions WHERE chunk_id IN ({_C})"
_GE = "SELECT id FROM glossary_entries WHERE document_id = :d"
_DELETES = [
    ("alignments", f"""rendered_sentence_id IN (SELECT id FROM rendered_sentences
                       WHERE rendering_version_id IN ({_RV}))"""),
    ("term_occurrences", f"rendering_version_id IN ({_RV}) OR entry_id IN ({_GE})"),
    ("background_notes", f"chunk_id IN ({_C}) OR entry_id IN ({_GE})"),
    ("self_checks", f"chunk_id IN ({_C})"),
    ("rendering_quality", f"rendering_version_id IN ({_RV})"),
    ("rendering_annotations", f"rendering_version_id IN ({_RV})"),
    ("rendering_notes", f"rendering_version_id IN ({_RV})"),
    ("context_layers", f"reading_unit_id IN ({_U})"),
    ("book_maps", "document_id = :d"),
    ("rendered_sentences", f"rendering_version_id IN ({_RV})"),
    ("rendering_versions", f"chunk_id IN ({_C})"),
    ("chunks", f"block_id IN ({_B})"),
    ("correction_decisions", f"block_id IN ({_B})"),
    ("corrections", f"block_id IN ({_B})"),
    ("repair_runs", "document_id = :d"),
    ("footnote_refs", f"block_id IN ({_B}) OR note_block_id IN ({_B})"),
    ("margin_locators", f"block_id IN ({_B})"),
    ("locators", f"block_id IN ({_B})"),
    ("source_sentences", f"block_id IN ({_B})"),
    ("blocks", f"reading_unit_id IN ({_U})"),
    ("preread_versions", f"reading_unit_id IN ({_U})"),
    ("render_jobs", f"reading_unit_id IN ({_U})"),
    ("reading_units", "document_id = :d"),
    ("glossary_entry_versions", f"entry_id IN ({_GE})"),
    ("glossary_entries", "document_id = :d"),
    ("boundary_sets", "document_id = :d"),
    ("quality_reports", "document_id = :d"),
    ("extracted_blocks", "extraction_id IN (SELECT id FROM extraction_records WHERE document_id = :d)"),
    ("extraction_records", "document_id = :d"),
    ("pages", "document_id = :d"),
    ("documents", "id = :d"),
]


def delete_document(db: Database, doc_id: str) -> dict[str, int]:
    """Permanently delete one document and everything derived from it (constitution IV exception).

    The only DELETE path in the application: the delete triggers refuse every DELETE unless a
    deletion_guard row exists, and this function holds one only inside its own transaction.
    Returns the number of rows deleted per table.
    """
    counts: dict[str, int] = {}
    with db.tx() as conn:
        # chunks.shown_version_id and rendering_versions.chunk_id point at each other.
        conn.execute("PRAGMA defer_foreign_keys = ON")
        conn.execute("INSERT INTO deletion_guard (document_id) VALUES (?)", (doc_id,))
        for table, where in _DELETES:
            counts[table] = conn.execute(f"DELETE FROM {table} WHERE {where}", {"d": doc_id}).rowcount
        conn.execute("DELETE FROM deletion_guard WHERE document_id = ?", (doc_id,))
    return counts


def set_title(db: Database, doc_id: str, title: str) -> None:
    with db.tx() as conn:
        conn.execute("UPDATE documents SET title = ? WHERE id = ?", (title, doc_id))


def insert_extraction(db: Database, *, document_id: str, extractor_version: str,
                      raw_text: str | None = None, removed_elements: list | None = None,
                      hyphenation_joins: list | None = None, warnings: list | None = None,
                      footnote_markers: list | None = None) -> str:
    ext_id = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO extraction_records (id, document_id, extractor_version, created_at, raw_text,
                   removed_elements, hyphenation_joins, warnings, footnote_markers)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ext_id, document_id, extractor_version, now_iso(), raw_text,
             dumps(removed_elements or []), dumps(hyphenation_joins or []), dumps(warnings or []),
             dumps(footnote_markers or [])),
        )
    return ext_id


def latest_extraction(db: Database, document_id: str):
    return db.one(
        "SELECT * FROM extraction_records WHERE document_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (document_id,),
    )


def insert_extracted_blocks(db: Database, extraction_id: str, blocks: list[dict[str, Any]]) -> list[str]:
    ids = []
    with db.tx() as conn:
        for seq, b in enumerate(blocks):
            bid = b.get("id") or new_id()
            conn.execute(
                """INSERT INTO extracted_blocks (id, extraction_id, seq, kind, text, page_index, y,
                       page_breaks, style, italics) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (bid, extraction_id, seq, b.get("kind", "paragraph"), b["text"], b.get("page_index"),
                 b.get("y"), dumps(b.get("page_breaks", [])), dumps(b.get("style", {})),
                 dumps(b.get("italics", []))),
            )
            ids.append(bid)
    return ids


def extracted_blocks(db: Database, extraction_id: str) -> list[dict[str, Any]]:
    rows = db.all("SELECT * FROM extracted_blocks WHERE extraction_id = ? ORDER BY seq", (extraction_id,))
    return [
        {**dict(r), "page_breaks": loads(r["page_breaks"], []), "style": loads(r["style"], {}),
         "italics": loads(r["italics"], [])}
        for r in rows
    ]


def insert_pages(db: Database, document_id: str, pages: list[dict[str, Any]]) -> list[str]:
    ids = []
    with db.tx() as conn:
        for p in pages:
            pid = new_id()
            conn.execute(
                """INSERT INTO pages (id, document_id, file_index, printed_label, width, height)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (pid, document_id, p["file_index"], p.get("printed_label"), p["width"], p["height"]),
            )
            ids.append(pid)
    return ids


def pages_for(db: Database, document_id: str):
    return db.all("SELECT * FROM pages WHERE document_id = ? ORDER BY file_index", (document_id,))


def insert_boundary_set(db: Database, *, document_id: str, source: str, status: str,
                        boundaries: list[dict[str, Any]], inferred: bool = False) -> str:
    bs_id = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO boundary_sets (id, document_id, source, status, boundaries, inferred, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (bs_id, document_id, source, status, dumps(boundaries), int(inferred), now_iso()),
        )
    return bs_id


def latest_boundary_set(db: Database, document_id: str, status: str | None = None):
    if status:
        return db.one(
            """SELECT * FROM boundary_sets WHERE document_id = ? AND status = ?
               ORDER BY created_at DESC, id DESC LIMIT 1""",
            (document_id, status),
        )
    return db.one(
        "SELECT * FROM boundary_sets WHERE document_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (document_id,),
    )
