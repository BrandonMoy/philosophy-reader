-- Sentence focus view (specs/004-sentence-focus-view data-model.md).
--
-- One added column and three append-only tables. Nothing existing is rebuilt: model_calls is untouched.

ALTER TABLE rendering_versions ADD COLUMN role_in_paragraph TEXT
    CHECK (role_in_paragraph IS NULL OR length(role_in_paragraph) <= 400);

CREATE TABLE rendering_notes (
    id                   TEXT PRIMARY KEY,
    rendering_version_id TEXT NOT NULL REFERENCES rendering_versions (id),
    kind                 TEXT NOT NULL CHECK (kind IN ('term_sense', 'scare_quotes', 'ambiguity', 'etymology',
                                                       'cross_reference')),
    source_sentence_id   TEXT NOT NULL REFERENCES source_sentences (id),
    char_start           INTEGER NOT NULL CHECK (char_start >= 0),
    char_end             INTEGER NOT NULL,
    text                 TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
    disputed             INTEGER NOT NULL DEFAULT 0 CHECK (disputed IN (0, 1)),
    ref_hint             TEXT CHECK (ref_hint IS NULL OR length(ref_hint) <= 100),
    ref_unit_id          TEXT REFERENCES reading_units (id),
    ref_segment_id       TEXT REFERENCES blocks (id),
    provenance_call_id   TEXT NOT NULL REFERENCES model_calls (id),
    CHECK (char_end > char_start),
    CHECK (ref_segment_id IS NULL OR ref_unit_id IS NOT NULL)
);
CREATE INDEX rendering_notes_version ON rendering_notes (rendering_version_id);

CREATE TABLE book_maps (
    id                  TEXT PRIMARY KEY,
    document_id         TEXT NOT NULL REFERENCES documents (id),
    version             INTEGER NOT NULL CHECK (version >= 1),
    built_from_unit_ids TEXT NOT NULL,
    text                TEXT NOT NULL,
    contents_survey     TEXT,
    survey_call_id      TEXT REFERENCES model_calls (id),
    created_at          TEXT NOT NULL,
    CHECK (contents_survey IS NULL OR survey_call_id IS NOT NULL),
    UNIQUE (document_id, version)
);

CREATE TABLE context_layers (
    id                       TEXT PRIMARY KEY,
    reading_unit_id          TEXT NOT NULL REFERENCES reading_units (id),
    first_source_sentence_id TEXT NOT NULL REFERENCES source_sentences (id),
    last_source_sentence_id  TEXT NOT NULL REFERENCES source_sentences (id),
    level                    TEXT NOT NULL CHECK (level IN ('section', 'book')),
    text                     TEXT NOT NULL CHECK (length(trim(text)) > 0),
    model                    TEXT NOT NULL,
    prompt_version           TEXT NOT NULL,
    input_hash               TEXT NOT NULL,
    source_text_sha256       TEXT NOT NULL,
    drawn_unit_ids           TEXT NOT NULL,
    book_map_id              TEXT REFERENCES book_maps (id),
    provenance_call_id       TEXT NOT NULL REFERENCES model_calls (id),
    created_at               TEXT NOT NULL,
    CHECK (level <> 'book' OR book_map_id IS NOT NULL)
);
CREATE INDEX context_layers_lookup ON context_layers (reading_unit_id, level, first_source_sentence_id);

CREATE TRIGGER rendering_notes_no_update BEFORE UPDATE ON rendering_notes
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_notes'); END;
CREATE TRIGGER rendering_notes_no_delete BEFORE DELETE ON rendering_notes
WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_notes'); END;
CREATE TRIGGER book_maps_no_update BEFORE UPDATE ON book_maps
BEGIN SELECT RAISE(ABORT, 'immutable: book_maps'); END;
CREATE TRIGGER book_maps_no_delete BEFORE DELETE ON book_maps
WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: book_maps'); END;
CREATE TRIGGER context_layers_no_update BEFORE UPDATE ON context_layers
BEGIN SELECT RAISE(ABORT, 'immutable: context_layers'); END;
CREATE TRIGGER context_layers_no_delete BEFORE DELETE ON context_layers
WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: context_layers'); END;
