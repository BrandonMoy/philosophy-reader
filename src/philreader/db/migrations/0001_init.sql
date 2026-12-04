-- Philosophy Reader schema v1 (specs/001-side-by-side-reader/data-model.md).
--
-- Immutable and append-only tables are protected by triggers, so no code path (repository
-- or otherwise) can UPDATE or DELETE their rows (Principles II and IV). Mutable columns:
--   documents.title; chunks.shown_version_id/status/failure_reason; render_jobs.status/confirmed_at;
--   settings.*.
-- Two tables are written when work starts and finalized exactly once:
--   model_calls (status 'pending' -> final) and preread_versions (status 'streaming' -> final),
-- so that outputs produced while a call streams can already reference their provenance row.
-- After finalization those rows are immutable too.

CREATE TABLE documents (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('pdf', 'text')),
    original_sha256 TEXT NOT NULL UNIQUE,
    original_path   TEXT,
    page_numbering  TEXT NOT NULL CHECK (page_numbering IN ('labels', 'inferred', 'file_index', 'none')),
    imported_at     TEXT NOT NULL,
    profile_id      TEXT NOT NULL DEFAULT 'philosophy',
    CHECK (kind = 'text' OR original_path IS NOT NULL)
);

CREATE TABLE extraction_records (
    id                TEXT PRIMARY KEY,
    document_id       TEXT NOT NULL REFERENCES documents(id),
    extractor_version TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    raw_text          TEXT,
    removed_elements  TEXT NOT NULL DEFAULT '[]',
    hyphenation_joins TEXT NOT NULL DEFAULT '[]',
    warnings          TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX ix_extraction_document ON extraction_records(document_id);

-- Paragraph-level output of an extraction run, before reading units exist. Boundary sets
-- refer to these ids; confirmed reading units copy their text into Blocks.
CREATE TABLE extracted_blocks (
    id            TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES extraction_records(id),
    seq           INTEGER NOT NULL CHECK (seq >= 0),
    kind          TEXT NOT NULL CHECK (kind IN ('paragraph', 'heading', 'note')),
    text          TEXT NOT NULL,
    page_index    INTEGER,            -- 0-based file index of the first page, NULL for pasted text
    y             REAL,               -- top of the first line on that page (points)
    page_breaks   TEXT NOT NULL DEFAULT '[]',  -- [{offset, page_index}] where the block's page changes
    style         TEXT NOT NULL DEFAULT '{}',  -- {size, bold, indent} used by heading cues
    UNIQUE (extraction_id, seq)
);

CREATE TABLE pages (
    id            TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES documents(id),
    file_index    INTEGER NOT NULL CHECK (file_index >= 0),
    printed_label TEXT,
    width         REAL NOT NULL,
    height        REAL NOT NULL,
    UNIQUE (document_id, file_index)
);

CREATE TABLE boundary_sets (
    id          TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id),
    source      TEXT NOT NULL CHECK (source IN ('bookmarks', 'headings', 'user', 'paste', 'none')),
    status      TEXT NOT NULL CHECK (status IN ('proposed', 'confirmed')),
    boundaries  TEXT NOT NULL,
    inferred    INTEGER NOT NULL DEFAULT 0 CHECK (inferred IN (0, 1)),
    created_at  TEXT NOT NULL
);
CREATE INDEX ix_boundary_document ON boundary_sets(document_id, created_at);

CREATE TABLE reading_units (
    id              TEXT PRIMARY KEY,
    document_id     TEXT NOT NULL REFERENCES documents(id),
    boundary_set_id TEXT NOT NULL REFERENCES boundary_sets(id),
    parent_id       TEXT REFERENCES reading_units(id),
    seq             INTEGER NOT NULL CHECK (seq >= 0),
    title           TEXT NOT NULL,
    level           INTEGER NOT NULL DEFAULT 1,
    text_sha256     TEXT NOT NULL,
    CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE INDEX ix_units_set ON reading_units(boundary_set_id, seq);

CREATE TABLE blocks (
    id                 TEXT PRIMARY KEY,
    reading_unit_id    TEXT NOT NULL REFERENCES reading_units(id),
    extracted_block_id TEXT REFERENCES extracted_blocks(id),
    seq                INTEGER NOT NULL CHECK (seq >= 0),
    kind               TEXT NOT NULL CHECK (kind IN ('paragraph', 'heading', 'note')),
    text               TEXT NOT NULL CHECK (length(text) > 0),
    text_sha256        TEXT NOT NULL,
    word_count         INTEGER NOT NULL CHECK (word_count >= 0),
    UNIQUE (reading_unit_id, seq)
);

CREATE TABLE source_sentences (
    id       TEXT PRIMARY KEY,
    block_id TEXT NOT NULL REFERENCES blocks(id),
    seq      INTEGER NOT NULL CHECK (seq >= 0),
    start    INTEGER NOT NULL CHECK (start >= 0),
    "end"    INTEGER NOT NULL,
    label    TEXT NOT NULL,
    CHECK ("end" > start),
    UNIQUE (block_id, seq)
);

CREATE TABLE locators (
    id       TEXT PRIMARY KEY,
    block_id TEXT NOT NULL REFERENCES blocks(id),
    offset   INTEGER NOT NULL CHECK (offset >= 0),
    scheme   TEXT NOT NULL CHECK (scheme IN ('page', 'verse', 'line')),
    page_id  TEXT REFERENCES pages(id),
    display  TEXT NOT NULL,
    CHECK (scheme <> 'page' OR page_id IS NOT NULL)
);
CREATE INDEX ix_locators_block ON locators(block_id, offset);

CREATE TABLE chunks (
    id                 TEXT PRIMARY KEY,
    block_id           TEXT NOT NULL REFERENCES blocks(id),
    seq                INTEGER NOT NULL CHECK (seq >= 0),
    first_sentence_seq INTEGER NOT NULL CHECK (first_sentence_seq >= 0),
    last_sentence_seq  INTEGER NOT NULL,
    part_of_split      INTEGER NOT NULL CHECK (part_of_split IN (0, 1)),
    text_sha256        TEXT NOT NULL,
    shown_version_id   TEXT REFERENCES rendering_versions(id),
    status             TEXT NOT NULL DEFAULT 'none'
                       CHECK (status IN ('none', 'pending', 'streaming', 'ready', 'failed')),
    failure_reason     TEXT,
    CHECK (last_sentence_seq >= first_sentence_seq),
    UNIQUE (block_id, seq)
);

CREATE TABLE model_calls (
    id              TEXT PRIMARY KEY,
    request_hash    TEXT NOT NULL,
    purpose         TEXT NOT NULL CHECK (purpose IN ('preread', 'render', 'render_repair',
                        'render_sentence', 'background', 'eval_render', 'eval_judge', 'eval_seed')),
    model_family    TEXT NOT NULL,
    model_resolved  TEXT NOT NULL,
    model_served    TEXT,
    prompt_id       TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    profile_id      TEXT NOT NULL,
    profile_version TEXT NOT NULL,
    params          TEXT NOT NULL,
    input_hashes    TEXT NOT NULL DEFAULT '{}',
    response        TEXT,
    stop_reason     TEXT,
    usage           TEXT NOT NULL DEFAULT '{}',
    est_cost_usd    REAL NOT NULL DEFAULT 0,
    status          TEXT NOT NULL CHECK (status IN ('pending', 'ok', 'error', 'refused', 'invalid', 'cache_hit')),
    error           TEXT,
    cache_of_call_id TEXT REFERENCES model_calls(id),
    started_at      TEXT NOT NULL,
    finished_at     TEXT
);
CREATE INDEX ix_calls_hash ON model_calls(request_hash, status);
CREATE INDEX ix_calls_started ON model_calls(started_at);

CREATE TABLE preread_versions (
    id                  TEXT PRIMARY KEY,
    reading_unit_id     TEXT NOT NULL REFERENCES reading_units(id),
    outline             TEXT NOT NULL DEFAULT '[]',
    role_notes          TEXT NOT NULL DEFAULT '{}',
    background_flags    TEXT NOT NULL DEFAULT '{}',
    glossary_candidates TEXT NOT NULL DEFAULT '[]',
    status              TEXT NOT NULL CHECK (status IN ('streaming', 'ready', 'failed')),
    provenance_call_id  TEXT REFERENCES model_calls(id),
    created_at          TEXT NOT NULL
);
CREATE INDEX ix_preread_unit ON preread_versions(reading_unit_id, created_at);

CREATE TABLE rendering_versions (
    id                  TEXT PRIMARY KEY,
    chunk_id            TEXT NOT NULL REFERENCES chunks(id),
    seq                 INTEGER NOT NULL CHECK (seq >= 1),
    author              TEXT NOT NULL CHECK (author IN ('ai', 'user')),
    based_on_version_id TEXT REFERENCES rendering_versions(id),
    request             TEXT NOT NULL,
    text                TEXT NOT NULL,
    preread_version_id  TEXT REFERENCES preread_versions(id),
    provenance_call_id  TEXT REFERENCES model_calls(id),
    validated_at        TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    CHECK (author = 'user' OR provenance_call_id IS NOT NULL),
    CHECK (author = 'ai' OR (provenance_call_id IS NULL AND based_on_version_id IS NOT NULL)),
    UNIQUE (chunk_id, seq)
);

CREATE TABLE rendered_sentences (
    id                   TEXT PRIMARY KEY,
    rendering_version_id TEXT NOT NULL REFERENCES rendering_versions(id),
    seq                  INTEGER NOT NULL CHECK (seq >= 0),
    text                 TEXT NOT NULL CHECK (length(trim(text)) > 0),
    author               TEXT NOT NULL CHECK (author IN ('ai', 'user')),
    UNIQUE (rendering_version_id, seq)
);

CREATE TABLE alignments (
    rendered_sentence_id TEXT NOT NULL REFERENCES rendered_sentences(id),
    source_sentence_id   TEXT NOT NULL REFERENCES source_sentences(id),
    PRIMARY KEY (rendered_sentence_id, source_sentence_id)
);

CREATE TABLE glossary_entries (
    id          TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id),
    key         TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE (document_id, key)
);

CREATE TABLE glossary_entry_versions (
    id             TEXT PRIMARY KEY,
    entry_id       TEXT NOT NULL REFERENCES glossary_entries(id),
    seq            INTEGER NOT NULL CHECK (seq >= 1),
    term           TEXT NOT NULL,
    surface_forms  TEXT NOT NULL DEFAULT '[]',
    rendered_as    TEXT NOT NULL,
    gloss          TEXT NOT NULL,
    origin         TEXT NOT NULL CHECK (origin IN ('ai', 'user')),
    state          TEXT NOT NULL CHECK (state IN ('active', 'removed')),
    source_call_id TEXT REFERENCES model_calls(id),
    created_at     TEXT NOT NULL,
    UNIQUE (entry_id, seq)
);

CREATE TABLE term_occurrences (
    id                   TEXT PRIMARY KEY,
    rendering_version_id TEXT NOT NULL REFERENCES rendering_versions(id),
    entry_id             TEXT NOT NULL REFERENCES glossary_entries(id),
    entry_version_id     TEXT NOT NULL REFERENCES glossary_entry_versions(id),
    rendered_sentence_id TEXT NOT NULL REFERENCES rendered_sentences(id),
    r_start              INTEGER NOT NULL CHECK (r_start >= 0),
    r_end                INTEGER NOT NULL,
    source_sentence_id   TEXT NOT NULL REFERENCES source_sentences(id),
    s_start              INTEGER NOT NULL CHECK (s_start >= 0),
    s_end                INTEGER NOT NULL,
    CHECK (r_end > r_start AND s_end > s_start)
);
CREATE INDEX ix_terms_version ON term_occurrences(rendering_version_id);
CREATE INDEX ix_terms_entry ON term_occurrences(entry_id);

CREATE TABLE background_notes (
    id                 TEXT PRIMARY KEY,
    chunk_id           TEXT REFERENCES chunks(id),
    entry_id           TEXT REFERENCES glossary_entries(id),
    topic              TEXT NOT NULL,
    text               TEXT NOT NULL,
    provenance_call_id TEXT NOT NULL REFERENCES model_calls(id),
    created_at         TEXT NOT NULL,
    CHECK (chunk_id IS NOT NULL OR entry_id IS NOT NULL)
);

CREATE TABLE render_jobs (
    id              TEXT PRIMARY KEY,
    reading_unit_id TEXT NOT NULL REFERENCES reading_units(id),
    estimate        TEXT NOT NULL DEFAULT '{}',
    confirmed_at    TEXT,
    status          TEXT NOT NULL CHECK (status IN ('running', 'paused', 'done', 'interrupted')),
    created_at      TEXT NOT NULL
);

CREATE TABLE self_checks (
    id                   TEXT PRIMARY KEY,
    chunk_id             TEXT NOT NULL REFERENCES chunks(id),
    rendering_version_id TEXT NOT NULL REFERENCES rendering_versions(id),
    before               TEXT NOT NULL CHECK (before IN ('yes', 'partly', 'no')),
    after                TEXT CHECK (after IS NULL OR after IN ('yes', 'partly', 'no')),
    created_at           TEXT NOT NULL
);

CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- ---------------------------------------------------------------------------------------
-- Immutability triggers
-- ---------------------------------------------------------------------------------------

CREATE TRIGGER extraction_records_no_update BEFORE UPDATE ON extraction_records BEGIN SELECT RAISE(ABORT, 'immutable: extraction_records'); END;
CREATE TRIGGER extraction_records_no_delete BEFORE DELETE ON extraction_records BEGIN SELECT RAISE(ABORT, 'immutable: extraction_records'); END;
CREATE TRIGGER extracted_blocks_no_update BEFORE UPDATE ON extracted_blocks BEGIN SELECT RAISE(ABORT, 'immutable: extracted_blocks'); END;
CREATE TRIGGER extracted_blocks_no_delete BEFORE DELETE ON extracted_blocks BEGIN SELECT RAISE(ABORT, 'immutable: extracted_blocks'); END;
CREATE TRIGGER pages_no_update BEFORE UPDATE ON pages BEGIN SELECT RAISE(ABORT, 'immutable: pages'); END;
CREATE TRIGGER pages_no_delete BEFORE DELETE ON pages BEGIN SELECT RAISE(ABORT, 'immutable: pages'); END;
CREATE TRIGGER boundary_sets_no_update BEFORE UPDATE ON boundary_sets BEGIN SELECT RAISE(ABORT, 'immutable: boundary_sets'); END;
CREATE TRIGGER boundary_sets_no_delete BEFORE DELETE ON boundary_sets BEGIN SELECT RAISE(ABORT, 'immutable: boundary_sets'); END;
CREATE TRIGGER reading_units_no_update BEFORE UPDATE ON reading_units BEGIN SELECT RAISE(ABORT, 'immutable: reading_units'); END;
CREATE TRIGGER reading_units_no_delete BEFORE DELETE ON reading_units BEGIN SELECT RAISE(ABORT, 'immutable: reading_units'); END;
CREATE TRIGGER blocks_no_update BEFORE UPDATE ON blocks BEGIN SELECT RAISE(ABORT, 'immutable: blocks'); END;
CREATE TRIGGER blocks_no_delete BEFORE DELETE ON blocks BEGIN SELECT RAISE(ABORT, 'immutable: blocks'); END;
CREATE TRIGGER source_sentences_no_update BEFORE UPDATE ON source_sentences BEGIN SELECT RAISE(ABORT, 'immutable: source_sentences'); END;
CREATE TRIGGER source_sentences_no_delete BEFORE DELETE ON source_sentences BEGIN SELECT RAISE(ABORT, 'immutable: source_sentences'); END;
CREATE TRIGGER locators_no_update BEFORE UPDATE ON locators BEGIN SELECT RAISE(ABORT, 'immutable: locators'); END;
CREATE TRIGGER locators_no_delete BEFORE DELETE ON locators BEGIN SELECT RAISE(ABORT, 'immutable: locators'); END;
CREATE TRIGGER rendering_versions_no_update BEFORE UPDATE ON rendering_versions BEGIN SELECT RAISE(ABORT, 'immutable: rendering_versions'); END;
CREATE TRIGGER rendering_versions_no_delete BEFORE DELETE ON rendering_versions BEGIN SELECT RAISE(ABORT, 'immutable: rendering_versions'); END;
CREATE TRIGGER rendered_sentences_no_update BEFORE UPDATE ON rendered_sentences BEGIN SELECT RAISE(ABORT, 'immutable: rendered_sentences'); END;
CREATE TRIGGER rendered_sentences_no_delete BEFORE DELETE ON rendered_sentences BEGIN SELECT RAISE(ABORT, 'immutable: rendered_sentences'); END;
CREATE TRIGGER alignments_no_update BEFORE UPDATE ON alignments BEGIN SELECT RAISE(ABORT, 'immutable: alignments'); END;
CREATE TRIGGER alignments_no_delete BEFORE DELETE ON alignments BEGIN SELECT RAISE(ABORT, 'immutable: alignments'); END;
CREATE TRIGGER glossary_entries_no_update BEFORE UPDATE ON glossary_entries BEGIN SELECT RAISE(ABORT, 'immutable: glossary_entries'); END;
CREATE TRIGGER glossary_entries_no_delete BEFORE DELETE ON glossary_entries BEGIN SELECT RAISE(ABORT, 'immutable: glossary_entries'); END;
CREATE TRIGGER glossary_entry_versions_no_update BEFORE UPDATE ON glossary_entry_versions BEGIN SELECT RAISE(ABORT, 'immutable: glossary_entry_versions'); END;
CREATE TRIGGER glossary_entry_versions_no_delete BEFORE DELETE ON glossary_entry_versions BEGIN SELECT RAISE(ABORT, 'immutable: glossary_entry_versions'); END;
CREATE TRIGGER term_occurrences_no_update BEFORE UPDATE ON term_occurrences BEGIN SELECT RAISE(ABORT, 'immutable: term_occurrences'); END;
CREATE TRIGGER term_occurrences_no_delete BEFORE DELETE ON term_occurrences BEGIN SELECT RAISE(ABORT, 'immutable: term_occurrences'); END;
CREATE TRIGGER background_notes_no_update BEFORE UPDATE ON background_notes BEGIN SELECT RAISE(ABORT, 'immutable: background_notes'); END;
CREATE TRIGGER background_notes_no_delete BEFORE DELETE ON background_notes BEGIN SELECT RAISE(ABORT, 'immutable: background_notes'); END;
CREATE TRIGGER self_checks_no_update BEFORE UPDATE ON self_checks BEGIN SELECT RAISE(ABORT, 'immutable: self_checks'); END;
CREATE TRIGGER self_checks_no_delete BEFORE DELETE ON self_checks BEGIN SELECT RAISE(ABORT, 'immutable: self_checks'); END;


CREATE TRIGGER documents_immutable_update BEFORE UPDATE OF
    id, kind, original_sha256, original_path, page_numbering, imported_at, profile_id ON documents
BEGIN SELECT RAISE(ABORT, 'immutable: documents (only title may change)'); END;
CREATE TRIGGER documents_no_delete BEFORE DELETE ON documents
BEGIN SELECT RAISE(ABORT, 'immutable: documents'); END;

CREATE TRIGGER chunks_immutable_update BEFORE UPDATE OF
    id, block_id, seq, first_sentence_seq, last_sentence_seq, part_of_split, text_sha256 ON chunks
BEGIN SELECT RAISE(ABORT, 'immutable: chunks (only shown_version_id, status, failure_reason may change)'); END;
CREATE TRIGGER chunks_no_delete BEFORE DELETE ON chunks
BEGIN SELECT RAISE(ABORT, 'immutable: chunks'); END;

CREATE TRIGGER render_jobs_immutable_update BEFORE UPDATE OF
    id, reading_unit_id, estimate, created_at ON render_jobs
BEGIN SELECT RAISE(ABORT, 'immutable: render_jobs'); END;
CREATE TRIGGER render_jobs_no_delete BEFORE DELETE ON render_jobs
BEGIN SELECT RAISE(ABORT, 'immutable: render_jobs'); END;

CREATE TRIGGER model_calls_finalize_once BEFORE UPDATE ON model_calls
WHEN OLD.status <> 'pending'
  OR NEW.id IS NOT OLD.id OR NEW.request_hash IS NOT OLD.request_hash
  OR NEW.purpose IS NOT OLD.purpose OR NEW.model_resolved IS NOT OLD.model_resolved
  OR NEW.params IS NOT OLD.params OR NEW.input_hashes IS NOT OLD.input_hashes
  OR NEW.prompt_id IS NOT OLD.prompt_id OR NEW.prompt_version IS NOT OLD.prompt_version
  OR NEW.profile_id IS NOT OLD.profile_id OR NEW.profile_version IS NOT OLD.profile_version
  OR NEW.started_at IS NOT OLD.started_at
BEGIN SELECT RAISE(ABORT, 'immutable: model_calls (finalized once)'); END;
CREATE TRIGGER model_calls_no_delete BEFORE DELETE ON model_calls
BEGIN SELECT RAISE(ABORT, 'immutable: model_calls'); END;

CREATE TRIGGER preread_finalize_once BEFORE UPDATE ON preread_versions
WHEN OLD.status <> 'streaming'
  OR NEW.id IS NOT OLD.id OR NEW.reading_unit_id IS NOT OLD.reading_unit_id
  OR NEW.outline IS NOT OLD.outline OR NEW.glossary_candidates IS NOT OLD.glossary_candidates
  OR NEW.created_at IS NOT OLD.created_at
BEGIN SELECT RAISE(ABORT, 'immutable: preread_versions (finalized once)'); END;
CREATE TRIGGER preread_no_delete BEFORE DELETE ON preread_versions
BEGIN SELECT RAISE(ABORT, 'immutable: preread_versions'); END;
