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
    c.execute("INSERT INTO extraction_records VALUES (?, ?, 'v', ?, 'raw', '[]', '[]', '[]')",
              (ids["extraction_id"], ids["document_id"], ts))
    c.execute("INSERT INTO extracted_blocks VALUES (?, ?, 0, 'paragraph', 'One. Two.', NULL, NULL, '[]', '{}')",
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
    c.execute("INSERT INTO rendering_versions VALUES (?, ?, 1, 'ai', NULL, '{}', 'One.', ?, ?, ?, ?)",
              (ids["rendering_version_id"], ids["chunk_id"], ids["preread_id"], ids["call_id"], ts, ts))
    c.execute("INSERT INTO rendered_sentences VALUES (?, ?, 0, 'One.', 'ai')",
              (ids["rsent_id"], ids["rendering_version_id"]))
    c.execute("INSERT INTO alignments VALUES (?, ?)", (ids["rsent_id"], ids["sentence_id"]))
    c.execute("INSERT INTO glossary_entries VALUES (?, ?, 'one', ?)", (ids["entry_id"], ids["document_id"], ts))
    c.execute("INSERT INTO glossary_entry_versions VALUES (?, ?, 1, 'One', '[\"One\"]', 'One', 'g', 'ai', "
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
    c.execute("COMMIT")
    return ids
