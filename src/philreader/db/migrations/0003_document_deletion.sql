-- Whole-document deletion (constitution 1.1.0, Principle IV exception).
--
-- The delete-blocking triggers stay, but each now lets a DELETE through while a row exists in
-- deletion_guard. Only db/repo/documents.delete_document writes that row, inside the same
-- transaction that deletes one document's rows, and removes it before committing; so every other
-- code path is still refused. model_calls keeps its unconditional trigger: the call log (and the
-- response cache) survives a document's deletion.
--
-- The 0002 tombstone column is dropped; removal is now a real delete.

CREATE TABLE deletion_guard (
    document_id TEXT PRIMARY KEY
);

ALTER TABLE documents DROP COLUMN removed_at;

DROP TRIGGER extraction_records_no_delete;
CREATE TRIGGER extraction_records_no_delete BEFORE DELETE ON extraction_records WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: extraction_records'); END;
DROP TRIGGER extracted_blocks_no_delete;
CREATE TRIGGER extracted_blocks_no_delete BEFORE DELETE ON extracted_blocks WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: extracted_blocks'); END;
DROP TRIGGER pages_no_delete;
CREATE TRIGGER pages_no_delete BEFORE DELETE ON pages WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: pages'); END;
DROP TRIGGER boundary_sets_no_delete;
CREATE TRIGGER boundary_sets_no_delete BEFORE DELETE ON boundary_sets WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: boundary_sets'); END;
DROP TRIGGER reading_units_no_delete;
CREATE TRIGGER reading_units_no_delete BEFORE DELETE ON reading_units WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: reading_units'); END;
DROP TRIGGER blocks_no_delete;
CREATE TRIGGER blocks_no_delete BEFORE DELETE ON blocks WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: blocks'); END;
DROP TRIGGER source_sentences_no_delete;
CREATE TRIGGER source_sentences_no_delete BEFORE DELETE ON source_sentences WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: source_sentences'); END;
DROP TRIGGER locators_no_delete;
CREATE TRIGGER locators_no_delete BEFORE DELETE ON locators WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: locators'); END;
DROP TRIGGER rendering_versions_no_delete;
CREATE TRIGGER rendering_versions_no_delete BEFORE DELETE ON rendering_versions WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: rendering_versions'); END;
DROP TRIGGER rendered_sentences_no_delete;
CREATE TRIGGER rendered_sentences_no_delete BEFORE DELETE ON rendered_sentences WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: rendered_sentences'); END;
DROP TRIGGER alignments_no_delete;
CREATE TRIGGER alignments_no_delete BEFORE DELETE ON alignments WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: alignments'); END;
DROP TRIGGER glossary_entries_no_delete;
CREATE TRIGGER glossary_entries_no_delete BEFORE DELETE ON glossary_entries WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: glossary_entries'); END;
DROP TRIGGER glossary_entry_versions_no_delete;
CREATE TRIGGER glossary_entry_versions_no_delete BEFORE DELETE ON glossary_entry_versions WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: glossary_entry_versions'); END;
DROP TRIGGER term_occurrences_no_delete;
CREATE TRIGGER term_occurrences_no_delete BEFORE DELETE ON term_occurrences WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: term_occurrences'); END;
DROP TRIGGER background_notes_no_delete;
CREATE TRIGGER background_notes_no_delete BEFORE DELETE ON background_notes WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: background_notes'); END;
DROP TRIGGER self_checks_no_delete;
CREATE TRIGGER self_checks_no_delete BEFORE DELETE ON self_checks WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: self_checks'); END;
DROP TRIGGER documents_no_delete;
CREATE TRIGGER documents_no_delete BEFORE DELETE ON documents WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: documents'); END;
DROP TRIGGER chunks_no_delete;
CREATE TRIGGER chunks_no_delete BEFORE DELETE ON chunks WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: chunks'); END;
DROP TRIGGER render_jobs_no_delete;
CREATE TRIGGER render_jobs_no_delete BEFORE DELETE ON render_jobs WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: render_jobs'); END;
DROP TRIGGER preread_no_delete;
CREATE TRIGGER preread_no_delete BEFORE DELETE ON preread_versions WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: preread_versions'); END;
