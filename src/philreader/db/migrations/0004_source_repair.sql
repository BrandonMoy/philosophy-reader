-- migrate: foreign_keys=off
-- Source repair (specs/002-source-repair, constitution 2.0.0 Principle II).
--
-- A layer of recorded corrections over the immutable extracted text, quality reports, footnote links,
-- marginal pagination, and the hash of the effective text each rendering was made from. model_calls is
-- rebuilt because SQLite cannot extend a CHECK constraint (purpose gains 'repair'); that needs foreign key
-- enforcement off while the table is swapped, which migrate() does for this header.

-- --- model_calls rebuild (purpose gains 'repair') --------------------------------------------------------

CREATE TABLE model_calls_new (
    id              TEXT PRIMARY KEY,
    request_hash    TEXT NOT NULL,
    purpose         TEXT NOT NULL CHECK (purpose IN ('preread', 'render', 'render_repair',
                        'render_sentence', 'background', 'eval_render', 'eval_judge', 'eval_seed', 'repair')),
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
INSERT INTO model_calls_new SELECT * FROM model_calls;
DROP TABLE model_calls;
ALTER TABLE model_calls_new RENAME TO model_calls;
CREATE INDEX ix_calls_hash ON model_calls(request_hash, status);
CREATE INDEX ix_calls_started ON model_calls(started_at);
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

-- --- new columns -----------------------------------------------------------------------------------------

ALTER TABLE extraction_records ADD COLUMN footnote_markers TEXT NOT NULL DEFAULT '[]';
ALTER TABLE rendering_versions ADD COLUMN source_text_sha256 TEXT;

-- --- quality reports -------------------------------------------------------------------------------------

CREATE TABLE quality_reports (
    id             TEXT PRIMARY KEY,
    document_id    TEXT NOT NULL REFERENCES documents(id),
    extraction_id  TEXT NOT NULL REFERENCES extraction_records(id),
    scorer_version TEXT NOT NULL,
    verdict        TEXT NOT NULL CHECK (verdict IN ('clean', 'damaged', 'unusable')),
    pages          TEXT NOT NULL DEFAULT '[]',
    worst_pages    TEXT NOT NULL DEFAULT '[]',
    structure      TEXT NOT NULL DEFAULT '{}',
    created_at     TEXT NOT NULL
);
CREATE INDEX ix_quality_document ON quality_reports(document_id, created_at);

-- --- repair runs, corrections, decisions ---------------------------------------------------------------

CREATE TABLE repair_runs (
    id            TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES documents(id),
    pages         TEXT NOT NULL DEFAULT '[]',
    estimate      TEXT NOT NULL DEFAULT '{}',
    confirmed_at  TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'partial', 'failed')),
    group_results TEXT NOT NULL DEFAULT '[]',
    created_at    TEXT NOT NULL,
    finished_at   TEXT
);
CREATE INDEX ix_repair_runs_document ON repair_runs(document_id, created_at);

CREATE TABLE corrections (
    id                 TEXT PRIMARY KEY,
    repair_run_id      TEXT NOT NULL REFERENCES repair_runs(id),
    block_id           TEXT NOT NULL REFERENCES blocks(id),
    sentence_id        TEXT NOT NULL REFERENCES source_sentences(id),
    orig_start         INTEGER NOT NULL CHECK (orig_start >= 0),
    orig_end           INTEGER NOT NULL,
    original           TEXT NOT NULL,
    replacement        TEXT,
    suggestion         TEXT,
    kind               TEXT NOT NULL CHECK (kind IN ('misread', 'run_together', 'split_word', 'stray_symbol', 'other')),
    confidence         TEXT NOT NULL CHECK (confidence IN ('confident', 'uncertain')),
    note               TEXT CHECK (note IS NULL OR length(note) <= 200),
    held_for_review    INTEGER NOT NULL DEFAULT 0 CHECK (held_for_review IN (0, 1)),
    provenance_call_id TEXT REFERENCES model_calls(id),
    created_at         TEXT NOT NULL,
    CHECK (orig_end > orig_start),
    CHECK (confidence <> 'confident' OR replacement IS NOT NULL),
    CHECK (confidence <> 'uncertain' OR replacement IS NULL)
);
CREATE INDEX ix_corrections_block ON corrections(block_id, orig_start, created_at);
CREATE INDEX ix_corrections_run ON corrections(repair_run_id);

CREATE TABLE correction_decisions (
    id            TEXT PRIMARY KEY,
    block_id      TEXT NOT NULL REFERENCES blocks(id),
    orig_start    INTEGER NOT NULL CHECK (orig_start >= 0),
    orig_end      INTEGER NOT NULL,
    correction_id TEXT REFERENCES corrections(id),
    decision      TEXT NOT NULL CHECK (decision IN ('accept', 'reject', 'edit', 'leave')),
    replacement   TEXT CHECK (replacement IS NULL OR length(replacement) <= 500),
    author        TEXT NOT NULL DEFAULT 'reader' CHECK (author IN ('reader', 'ai_suggestion')),
    decided_at    TEXT NOT NULL,
    CHECK (orig_end > orig_start),
    CHECK (decision <> 'edit' OR replacement IS NOT NULL)
);
CREATE INDEX ix_decisions_block ON correction_decisions(block_id, orig_start, decided_at);

-- --- footnote links and marginal pagination -------------------------------------------------------------

CREATE TABLE footnote_refs (
    id            TEXT PRIMARY KEY,
    block_id      TEXT NOT NULL REFERENCES blocks(id),
    offset        INTEGER NOT NULL CHECK (offset >= 0),
    marker        TEXT NOT NULL,
    note_block_id TEXT REFERENCES blocks(id),
    linked        INTEGER NOT NULL CHECK (linked IN (0, 1)),
    CHECK (linked = 0 OR note_block_id IS NOT NULL)
);
CREATE INDEX ix_footnote_refs_block ON footnote_refs(block_id, offset);

CREATE TABLE margin_locators (
    id       TEXT PRIMARY KEY,
    block_id TEXT NOT NULL REFERENCES blocks(id),
    offset   INTEGER NOT NULL CHECK (offset >= 0),
    page_id  TEXT NOT NULL REFERENCES pages(id),
    display  TEXT NOT NULL
);
CREATE INDEX ix_margin_locators_block ON margin_locators(block_id, offset);

-- --- immutability / delete guard -----------------------------------------------------------------------------

CREATE TRIGGER quality_reports_no_update BEFORE UPDATE ON quality_reports BEGIN SELECT RAISE(ABORT, 'immutable: quality_reports'); END;
CREATE TRIGGER quality_reports_no_delete BEFORE DELETE ON quality_reports WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: quality_reports'); END;

-- repair_runs: status, group_results, and finished_at are finalized as the run progresses (like render_jobs).
CREATE TRIGGER repair_runs_immutable_update BEFORE UPDATE OF
    id, document_id, pages, estimate, confirmed_at, created_at ON repair_runs
BEGIN SELECT RAISE(ABORT, 'immutable: repair_runs'); END;
CREATE TRIGGER repair_runs_no_delete BEFORE DELETE ON repair_runs WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: repair_runs'); END;

CREATE TRIGGER corrections_no_update BEFORE UPDATE ON corrections BEGIN SELECT RAISE(ABORT, 'immutable: corrections'); END;
CREATE TRIGGER corrections_no_delete BEFORE DELETE ON corrections WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: corrections'); END;

CREATE TRIGGER correction_decisions_no_update BEFORE UPDATE ON correction_decisions BEGIN SELECT RAISE(ABORT, 'immutable: correction_decisions'); END;
CREATE TRIGGER correction_decisions_no_delete BEFORE DELETE ON correction_decisions WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: correction_decisions'); END;

CREATE TRIGGER footnote_refs_no_update BEFORE UPDATE ON footnote_refs BEGIN SELECT RAISE(ABORT, 'immutable: footnote_refs'); END;
CREATE TRIGGER footnote_refs_no_delete BEFORE DELETE ON footnote_refs WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: footnote_refs'); END;

CREATE TRIGGER margin_locators_no_update BEFORE UPDATE ON margin_locators BEGIN SELECT RAISE(ABORT, 'immutable: margin_locators'); END;
CREATE TRIGGER margin_locators_no_delete BEFORE DELETE ON margin_locators WHEN NOT EXISTS (SELECT 1 FROM deletion_guard)
BEGIN SELECT RAISE(ABORT, 'immutable: margin_locators'); END;
