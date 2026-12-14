-- Rendering quality (specs/003-rendering-quality data-model.md).
--
-- Two append-only tables and three added columns. Nothing existing is rebuilt: model_calls is untouched.

ALTER TABLE glossary_entry_versions ADD COLUMN kind TEXT NOT NULL DEFAULT 'term'
    CHECK (kind IN ('term', 'special_sense', 'foreign'));
ALTER TABLE glossary_entry_versions ADD COLUMN confusable_with TEXT NOT NULL DEFAULT '[]';
ALTER TABLE extracted_blocks ADD COLUMN italics TEXT NOT NULL DEFAULT '[]';

CREATE TABLE rendering_annotations (
    id                   TEXT PRIMARY KEY,
    rendering_version_id TEXT NOT NULL REFERENCES rendering_versions (id),
    kind                 TEXT NOT NULL CHECK (kind IN ('gloss', 'reading', 'ambiguity', 'ordinary_sense', 'not_foreign')),
    entry_version_id     TEXT REFERENCES glossary_entry_versions (id),
    source_sentence_id   TEXT REFERENCES source_sentences (id),
    rendered_sentence_id TEXT REFERENCES rendered_sentences (id),
    r_start              INTEGER,
    r_end                INTEGER,
    word                 TEXT,
    gloss                TEXT CHECK (gloss IS NULL OR length(gloss) <= 200),
    CHECK (kind != 'ordinary_sense' OR entry_version_id IS NOT NULL),
    CHECK (kind NOT IN ('gloss', 'reading', 'ambiguity')
           OR (source_sentence_id IS NOT NULL AND rendered_sentence_id IS NOT NULL)),
    CHECK (kind NOT IN ('gloss', 'reading', 'not_foreign') OR word IS NOT NULL)
);
CREATE INDEX rendering_annotations_version ON rendering_annotations (rendering_version_id);

CREATE TABLE rendering_quality (
    id                   TEXT PRIMARY KEY,
    rendering_version_id TEXT NOT NULL REFERENCES rendering_versions (id),
    checker_version      TEXT NOT NULL,
    quality              TEXT NOT NULL,
    created_at           TEXT NOT NULL,
    UNIQUE (rendering_version_id, checker_version)
);

CREATE TRIGGER rendering_annotations_no_update BEFORE UPDATE ON rendering_annotations
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_annotations'); END;
CREATE TRIGGER rendering_annotations_no_delete BEFORE DELETE ON rendering_annotations
WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_annotations'); END;
CREATE TRIGGER rendering_quality_no_update BEFORE UPDATE ON rendering_quality
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_quality'); END;
CREATE TRIGGER rendering_quality_no_delete BEFORE DELETE ON rendering_quality
WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_quality'); END;
