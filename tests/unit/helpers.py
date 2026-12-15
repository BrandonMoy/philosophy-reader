"""Seed one row in every table (raw SQL, independent of the services)."""

from philreader.db.connection import new_id, now_iso


def seed_minimal(db) -> dict:
    c = db.conn
    ts = now_iso()
    ids = {k: new_id() for k in (
        "document_id", "extraction_id", "xblock_id", "page_id", "bset_id", "unit_id", "block_id",
        "sentence_id", "chunk_id", "call_id", "preread_id", "rendering_version_id", "rsent_id",
        "entry_id", "entry_version_id", "term_id", "bg_id", "job_id", "self_check_id", "locator_id")}
    c.execute("BEGIN")
    c.execute("""INSERT INTO documents (id, title, kind, original_sha256, original_path, page_numbering,
                     imported_at, profile_id) VALUES (?, 'T', 'text', ?, NULL, 'none', ?, 'philosophy')""",
              (ids["document_id"], "sha-" + ids["document_id"], ts))
    c.execute("INSERT INTO extraction_records (id, document_id, extractor_version, created_at, raw_text, "
              "removed_elements, hyphenation_joins, warnings) VALUES (?, ?, 'v', ?, 'raw', '[]', '[]', '[]')",
              (ids["extraction_id"], ids["document_id"], ts))
    c.execute("INSERT INTO extracted_blocks (id, extraction_id, seq, kind, text, page_index, y, page_breaks, style) VALUES (?, ?, 0, 'paragraph', 'One. Two.', NULL, NULL, '[]', '{}')",
              (ids["xblock_id"], ids["extraction_id"]))
    c.execute("INSERT INTO pages VALUES (?, ?, 0, '1', 600, 800)", (ids["page_id"], ids["document_id"]))
    c.execute("INSERT INTO boundary_sets VALUES (?, ?, 'paste', 'confirmed', '[]', 0, ?)",
              (ids["bset_id"], ids["document_id"], ts))
    c.execute("INSERT INTO reading_units VALUES (?, ?, ?, NULL, 0, 'U', 1, 'h')",
              (ids["unit_id"], ids["document_id"], ids["bset_id"]))
    c.execute("INSERT INTO blocks VALUES (?, ?, ?, 0, 'paragraph', 'One. Two.', 'h', 2)",
              (ids["block_id"], ids["unit_id"], ids["xblock_id"]))
    c.execute('INSERT INTO source_sentences VALUES (?, ?, 0, 0, 4, \'s1.1\')', (ids["sentence_id"], ids["block_id"]))
    c.execute("INSERT INTO locators VALUES (?, ?, 0, 'page', ?, '1')",
              (ids["locator_id"], ids["block_id"], ids["page_id"]))
    c.execute("INSERT INTO chunks (id, block_id, seq, first_sentence_seq, last_sentence_seq, part_of_split, "
              "text_sha256) VALUES (?, ?, 0, 0, 0, 0, 'h')", (ids["chunk_id"], ids["block_id"]))
    c.execute("INSERT INTO model_calls (id, request_hash, purpose, model_family, model_resolved, prompt_id, "
              "prompt_version, profile_id, profile_version, params, status, started_at) "
              "VALUES (?, 'h', 'render', 'opus', 'm', 'render', '1', 'philosophy', '1', '{}', 'ok', ?)",
              (ids["call_id"], ts))
    c.execute("INSERT INTO preread_versions VALUES (?, ?, '[]', '{}', '{}', '[]', 'ready', ?, ?)",
              (ids["preread_id"], ids["unit_id"], ids["call_id"], ts))
    c.execute("INSERT INTO rendering_versions (id, chunk_id, seq, author, based_on_version_id, request, text, "
              "preread_version_id, provenance_call_id, validated_at, created_at) "
              "VALUES (?, ?, 1, 'ai', NULL, '{}', 'One.', ?, ?, ?, ?)",
              (ids["rendering_version_id"], ids["chunk_id"], ids["preread_id"], ids["call_id"], ts, ts))
    c.execute("INSERT INTO rendered_sentences VALUES (?, ?, 0, 'One.', 'ai')",
              (ids["rsent_id"], ids["rendering_version_id"]))
    c.execute("INSERT INTO alignments VALUES (?, ?)", (ids["rsent_id"], ids["sentence_id"]))
    c.execute("INSERT INTO glossary_entries VALUES (?, ?, 'one', ?)", (ids["entry_id"], ids["document_id"], ts))
    c.execute("INSERT INTO glossary_entry_versions (id, entry_id, seq, term, surface_forms, rendered_as, gloss, origin, state, source_call_id, created_at) VALUES (?, ?, 1, 'One', '[\"One\"]', 'One', 'g', 'ai', "
              "'active', ?, ?)", (ids["entry_version_id"], ids["entry_id"], ids["call_id"], ts))
    c.execute("INSERT INTO term_occurrences VALUES (?, ?, ?, ?, ?, 0, 3, ?, 0, 3)",
              (ids["term_id"], ids["rendering_version_id"], ids["entry_id"], ids["entry_version_id"],
               ids["rsent_id"], ids["sentence_id"]))
    c.execute("INSERT INTO background_notes VALUES (?, ?, NULL, 't', 'x', ?, ?)",
              (ids["bg_id"], ids["chunk_id"], ids["call_id"], ts))
    c.execute("INSERT INTO render_jobs VALUES (?, ?, '{}', ?, 'running', ?)",
              (ids["job_id"], ids["unit_id"], ts, ts))
    c.execute("INSERT INTO self_checks VALUES (?, ?, ?, 'yes', NULL, ?)",
              (ids["self_check_id"], ids["chunk_id"], ids["rendering_version_id"], ts))
    # Source repair (spec 002): one row in every new table.
    if c.execute("SELECT 1 FROM sqlite_master WHERE name = 'quality_reports'").fetchone():  # absent before 0004
        c.execute("INSERT INTO quality_reports (id, document_id, extraction_id, scorer_version, verdict, created_at) "
                  "VALUES (?, ?, ?, '1', 'damaged', ?)", (new_id(), ids["document_id"], ids["extraction_id"], ts))
        run_id = new_id()
        c.execute("INSERT INTO repair_runs (id, document_id, pages, estimate, confirmed_at, status, group_results, "
                  "created_at) VALUES (?, ?, '[0]', '{}', ?, 'running', '[]', ?)", (run_id, ids["document_id"], ts, ts))
        corr_id = new_id()
        c.execute("INSERT INTO corrections (id, repair_run_id, block_id, sentence_id, orig_start, orig_end, original, "
                  "replacement, kind, confidence, created_at) VALUES (?, ?, ?, ?, 0, 3, 'One', 'Won', 'misread', "
                  "'confident', ?)", (corr_id, run_id, ids["block_id"], ids["sentence_id"], ts))
        c.execute("INSERT INTO correction_decisions (id, block_id, orig_start, orig_end, correction_id, decision, "
                  "author, decided_at) VALUES (?, ?, 0, 3, ?, 'accept', 'reader', ?)",
                  (new_id(), ids["block_id"], corr_id, ts))
        c.execute("INSERT INTO footnote_refs (id, block_id, offset, marker, note_block_id, linked) "
                  "VALUES (?, ?, 3, '1', NULL, 0)", (new_id(), ids["block_id"]))
        c.execute("INSERT INTO margin_locators (id, block_id, offset, page_id, display) VALUES (?, ?, 0, ?, 'H. 54')",
                  (new_id(), ids["block_id"], ids["page_id"]))
    # Rendering quality (spec 003): one row in both new tables.
    if c.execute("SELECT 1 FROM sqlite_master WHERE name = 'rendering_quality'").fetchone():  # absent before 0005
        c.execute("INSERT INTO rendering_annotations (id, rendering_version_id, kind, word) "
                  "VALUES (?, ?, 'not_foreign', 'bei')", (new_id(), ids["rendering_version_id"]))
        c.execute("INSERT INTO rendering_quality (id, rendering_version_id, checker_version, quality, created_at) "
                  "VALUES (?, ?, 'seed', '{}', ?)", (new_id(), ids["rendering_version_id"], ts))
    # Sentence focus (spec 004): one row in every new table.
    if c.execute("SELECT 1 FROM sqlite_master WHERE name = 'rendering_notes'").fetchone():  # absent before 0006
        map_id = new_id()
        c.execute("INSERT INTO rendering_notes (id, rendering_version_id, kind, source_sentence_id, char_start, "
                  "char_end, text, ref_unit_id, ref_segment_id, provenance_call_id) "
                  "VALUES (?, ?, 'term_sense', ?, 0, 3, 'n', ?, ?, ?)",
                  (new_id(), ids["rendering_version_id"], ids["sentence_id"], ids["unit_id"], ids["block_id"],
                   ids["call_id"]))
        c.execute("INSERT INTO book_maps (id, document_id, version, built_from_unit_ids, text, created_at) "
                  "VALUES (?, ?, 1, '[]', '', ?)", (map_id, ids["document_id"], ts))
        c.execute("INSERT INTO context_layers (id, reading_unit_id, first_source_sentence_id, "
                  "last_source_sentence_id, level, text, model, prompt_version, input_hash, source_text_sha256, "
                  "drawn_unit_ids, book_map_id, provenance_call_id, created_at) "
                  "VALUES (?, ?, ?, ?, 'book', 't', 'm', '1', 'h', 'h', '[]', ?, ?, ?)",
                  (new_id(), ids["unit_id"], ids["sentence_id"], ids["sentence_id"], map_id, ids["call_id"], ts))
    c.execute("COMMIT")
    return ids


def seed_block(db, ids: dict, text: str, *, seq: int = 5, sentences: list[tuple[int, int]] | None = None) -> dict:
    """Add one more block (with its sentences and one chunk covering all of them) to a seeded unit.

    ``sentences`` are (start, end) offsets; by default the whole text is one sentence.
    """
    from philreader.db.connection import sha256_nfc

    spans = sentences or [(0, len(text))]
    block_id = new_id()
    with db.tx() as c:
        c.execute("INSERT INTO blocks VALUES (?, ?, ?, ?, 'paragraph', ?, ?, ?)",
                  (block_id, ids["unit_id"], ids["xblock_id"], seq, text, sha256_nfc(text), len(text.split())))
        sentence_ids = []
        for i, (s, e) in enumerate(spans):
            sid = new_id()
            c.execute('INSERT INTO source_sentences VALUES (?, ?, ?, ?, ?, ?)', (sid, block_id, i, s, e, f"s{seq}.{i + 1}"))
            sentence_ids.append(sid)
        chunk_id = new_id()
        c.execute("INSERT INTO chunks (id, block_id, seq, first_sentence_seq, last_sentence_seq, part_of_split, "
                  "text_sha256) VALUES (?, ?, 0, 0, ?, 0, ?)",
                  (chunk_id, block_id, len(spans) - 1, sha256_nfc(text[spans[0][0]:spans[-1][1]])))
    return {"block_id": block_id, "sentence_ids": sentence_ids, "chunk_id": chunk_id}
