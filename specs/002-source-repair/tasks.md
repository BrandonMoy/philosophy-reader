---

description: "Task list for Detect Damaged Text Layers and Repair Source Text Visibly"
---

# Tasks: Detect Damaged Text Layers and Repair Source Text Visibly

**Input**: Design documents from `specs/002-source-repair/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md). Feature 001 is implemented on this branch.

**Tests**: Included. Constitution Principle XI requires failing tests **before** implementation of quality scoring, footnote-marker rules, the repair validator, effective text and the offset map, correction decisions, and caching of repair calls. Other stories also get tests first because their behavior is user-visible. The default test run is offline; the live repair evaluation is a separate command.

**Organization**: Tasks are grouped by user story (US1–US7 from the spec) so each can be implemented and tested independently once Phase 2 is done.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1–US7, from spec.md
- Constrained fields are cited as `data-model.md Entity.field`; the data model is the canonical definition

## Path Conventions

Single Python project (`src/philreader/`, `tests/`) plus `profiles/`, `eval/`, as in [plan.md](plan.md#source-code-repository-root). Run tests with `uv run pytest` (offline, socket-guarded).

---

## Phase 1: Setup

**Purpose**: fixtures, data files, and markers that every later task needs

- [X] T001 [P] Add the vendored English word list `src/philreader/ingest/wordlist.txt` (one lowercase word per line, built from public-domain texts already in `tests/fixtures/texts/`) and a provenance note `src/philreader/ingest/wordlist.README.md` naming the source texts (research R1; Principle VI)
- [X] T002 [P] Create the seeded-damage generator `tests/fixtures/damage.py`: takes public-domain passages and applies OCR-style damage (letter confusions `m→rn`, `l→1`, case flips like `wiH`, run-together words, fused footnote markers, stray symbols) and returns damaged text, an answer key `{original span → correct}`, and a list of protected items (bracketed foreign words, Greek, hyphenated coinages) that must stay unchanged (research R10)
- [X] T003 [P] Add the git-ignored folder `tests/fixtures/local/` to `.gitignore`, register a `local` pytest marker in `pyproject.toml`, and add `tests/local/conftest.py` that skips the `local` tests when the folder is missing (FR-022)
- [X] T004 Extend `tests/fixtures/make_pdfs.py` to write damaged-OCR PDF variants into `tests/fixtures/generated/` (a clean PDF, a damaged PDF using T002 damage with printed folios and footnotes, an unusable PDF whose text layer is mostly junk, and a PDF with a mid-sentence page break, marginal pagination `H. 54`, and an OCR-damaged folio) (depends on T002) Name the generated fixture files with spaces and non-ASCII characters and store one at a path over 260 characters (Principle XIII).

---

## Phase 2: Foundational (blocking prerequisites)

**Purpose**: the correction layer, effective text, migration, and call-log support that US1–US7 build on

**⚠️ CRITICAL**: no user story work starts until this phase is complete. Write the tests first and see them fail.

### Tests first

- [X] T005 [P] Write `tests/unit/test_effective_text.py`: effective text of a block applies in-force corrections left to right; the offset map converts orig↔effective both ways; run-together splits (longer replacement) and word merges (shorter) keep sentence spans mappable; a correction outside one sentence is rejected; the original text is untouched (research R2; `data-model.md Correction.orig_start`, `Correction.orig_end`, `Correction.replacement`)
- [X] T006 [P] Write `tests/unit/test_corrections_repo.py`: status derivation table from data-model.md ("Status and in force"): applied, accepted, rejected, edited, uncertain, left; `data-model.md Correction.confidence`, `Correction.held_for_review`, `CorrectionDecision.decision`; decisions are append-only, newest wins; proposals for a span that already has a decision are discarded; two in-force corrections never overlap Also: decisions carry `data-model.md CorrectionDecision.author` (`reader` or `ai_suggestion`); a `held` correction becomes in force only after an `accept` decision; `leave` clears the uncertain flag without changing text; `data-model.md CorrectionDecision.replacement` is required for `edit` and limited to 500 characters; `data-model.md Correction.note` is limited to 200 characters.
- [X] T007 [P] Write `tests/unit/test_migration_0004.py`: migration applies on a database holding 001 data (renderings, model_calls rows); `model_calls` rows, indexes, update-guard trigger, and unconditional delete trigger survive the rebuild and `purpose = 'repair'` is accepted; `rendering_versions.source_text_sha256` is NULL for old rows; new tables refuse DELETE outside the document-deletion path
- [X] T008 [P] Extend `tests/unit/test_db_immutability.py`: no UPDATE or DELETE path for `quality_reports`, `repair_runs`, `corrections`, `correction_decisions`, `footnote_refs`, `margin_locators`; whole-document deletion removes their rows and still leaves `model_calls`

### Implementation

- [X] T009 Write `src/philreader/db/migrations/0004_source_repair.sql`: create `quality_reports`, `repair_runs`, `corrections`, `correction_decisions`, `footnote_refs`, `margin_locators` with the fields and CHECK constraints in data-model.md (`QualityReport.verdict`, `RepairRun.status`, `Correction.kind`, `Correction.confidence`, `CorrectionDecision.decision`); add `extraction_records.footnote_markers`, `rendering_versions.source_text_sha256`; rebuild `model_calls` with `'repair'` added to its `purpose` CHECK, recreating its indexes and triggers; add delete-guard triggers for every new table (pattern of `0003_document_deletion.sql`) (makes T007 pass) Include `data-model.md CorrectionDecision.author` and `CorrectionDecision.replacement` (≤ 500 characters), `Correction.note` (≤ 200 characters), and `Correction.suggestion` (nullable; never applied).
- [X] T010 [P] Implement `src/philreader/db/repo/corrections.py`: insert runs and corrections (append-only), insert decisions, status derivation, listing by page/status, discard of proposals for decided spans (`data-model.md CorrectionDecision.decision`, `Correction.held_for_review`) (makes T006 pass) Implement `data-model.md Correction.suggestion` (nullable, never applied), `CorrectionDecision.replacement`, and `CorrectionDecision.author`; the held→accept path ("apply anyway") is an ordinary accept decision.
- [X] T011 [P] Implement `src/philreader/db/repo/quality.py`: insert and read latest `quality_reports` row (`data-model.md QualityReport.verdict`, `QualityReport.pages`, `QualityReport.worst_pages`, `QualityReport.structure`)
- [X] T012 Implement `src/philreader/repair/__init__.py` and `src/philreader/repair/effective.py`: `effective_block(block_id)`, offset map, `effective_chunk_text(chunk_id)`, per-block in-memory cache invalidated on decisions and repair runs, and `effective_chunk_hash` (research R2, R8) (makes T005 pass; depends on T010) The effective text uses `data-model.md Correction.sentence_id` to enforce that a correction stays inside one sentence, and maps `footnote_refs` and `margin_locators` offsets as well as locators.
- [X] T013 Update `src/philreader/db/repo/documents.py` so `delete_document` also deletes the new tables inside its transaction (makes T008 pass; depends on T009)
- [X] T014 [P] Add the `'repair'` purpose to `src/philreader/render/client.py`, `src/philreader/render/cache.py` (request hash covers the repair request), `src/philreader/db/repo/calls.py`, and `FakeModelClient` in `tests/unit/helpers.py` so repair calls are logged with usage and cost, cached, and replayable from recordings
- [X] T015 [P] Write `tests/integration/test_settings_repair.py` first (default 0.15; values outside 0.05–0.40 rejected), then add settings keys `repair.max_page_change` (default 0.15, range 0.05–0.40), `view.show_corrections` (default true), `view.show_original` (default false) in `src/philreader/server/routes_settings.py` and `src/philreader/db/repo/settings.py`

**Checkpoint**: migration, repositories, and effective text work; all Phase 2 tests pass.

---

## Phase 3: User Story 1 - Know whether the text layer is usable (Priority: P1) 🎯 MVP

**Goal**: score every page and classify the document as clean, damaged, or unusable on import, and on first open for earlier imports, with no model call.

**Independent Test**: import the clean, damaged, and unusable fixture PDFs; verify verdicts and the worst-page list; open a pre-existing document and see it scored without any model call.

### Tests for User Story 1

- [X] T016 [P] [US1] Write `tests/unit/test_quality_score.py`: signal rates (unknown words, mixed-case-inside-word, digit-before-word, stray symbols, run-together tokens, speck lines); recurring tokens (3+ times or in glossary) never count as damage; page and document verdict rules (research R1); a labeled set of clean and damaged fixture pages is ≥ 95% correct (SC-003); scoring a 600-page text is under 5 s
- [X] T017 [P] [US1] Write `tests/integration/test_quality_api.py`: `GET /api/documents/{id}/quality` scores on first call and caches the report; import stores a report; a pre-existing document (built through the 001 import path) is scored on open with the model client forbidden (FR-001a); unusable verdict shows no repair option; `GET /api/documents` includes `quality`

### Implementation for User Story 1

- [X] T018 [US1] Implement `src/philreader/ingest/quality.py`: per-page signals, scores, reasons, verdicts, worst-page list, and structure counters (`data-model.md QualityReport.pages`, `QualityReport.verdict`, `QualityReport.structure`); thresholds in one constants block marked *initial* (makes T016 pass; depends on T001, T011)
- [X] T019 [US1] Call scoring from `src/philreader/ingest/pdf_import.py` after extraction and add `ensure_quality_report(document_id)` for documents without a report (no model call; `data-model.md QualityReport.extraction_id`, `QualityReport.scorer_version`)
- [X] T020 [US1] Add `src/philreader/server/routes_repair.py` with `GET /api/documents/{id}/quality` per [contracts/http-api.md](contracts/http-api.md), register it in `src/philreader/server/app.py`, and add `quality` to the document list in `src/philreader/server/routes_documents.py` (makes T017 pass)
- [X] T021 [P] [US1] Write `tests/ui/test_repair_view.py` (first part): a damaged document shows the dismissible, non-modal banner with the page count; dismissing it leaves reading unaffected; an unusable document says repair will not be attempted; "Details" lists the worst pages with reasons and a "view original page" action Also: each listed page offers "Repair this page" (spec FR-008).
- [X] T022 [US1] Implement the quality banner and details panel in `src/philreader/static/js/repair.js` and `src/philreader/static/css/reader.css` per [contracts/ui-repair-view.md](contracts/ui-repair-view.md) (quality banner section); wire it into `src/philreader/static/js/reader.js` and `src/philreader/static/js/library.js`; use `textContent` only (makes T021 pass)

**Checkpoint**: US1 is fully functional and testable alone (the MVP): you can see whether a document is damaged.

---

## Phase 4: User Story 2 - Clean up structure deterministically (Priority: P1)

**Goal**: page markers never appear in body text; fused footnote markers are separated and linked; paragraphs continue across page breaks without injected text.

**Independent Test**: import the damaged fixture; the source cell text contains no page marker; fused markers are split and linked; a cross-page paragraph reads continuously.

### Tests for User Story 2

- [X] T023 [P] [US2] Write `tests/unit/test_footnote_markers.py`: `Dasein2`, `demonstration1`, `kind.t` separate only when the same logical page has a note starting with that marker; `ii` and `*` markers match exactly; ordinary words (`tit`, `ii` as a word), numbers (`1927`, `section 12`), and unmatched candidates are never touched; unlinked markers are counted; ≥ 95% of seeded markers are separated and linked (SC-002; `data-model.md FootnoteRef.linked`, `FootnoteRef.marker`)
- [X] T024 [P] [US2] Write `tests/unit/test_extract_structure.py`: with extractor 1.2.0 the extraction record keeps each original surface in `footnote_markers`; running elements, margin numbers, and hyphenation joins are unchanged; a block's text never contains `PDF p.` or locator strings; a paragraph crossing a page break is one block with a page break entry (FR-005)
- [X] T025 [P] [US2] Write `tests/integration/test_reextract_keeps_renderings.py`: re-extracting a 001 document with the new extractor keeps its renderings and glossary visible and marks them as made from the older extraction; block ids carry forward as 001's `carried_forward` intends; if they cannot, the test documents the deferral (plan risk) Also: re-importing an identical file after corrections exist opens the existing document with its corrections and decisions intact.
- [X] T026 [P] [US2] Extend `tests/ui/test_repair_view.py`: for every row the source cell's text content equals the effective block text (no marker characters), including a paragraph with a mid-sentence page break; the break shows as a margin marker that is not selectable and not copied; footnote markers render as keyboard-reachable superscripts from `footnote_refs` (FR-003, FR-020, SC-001)

### Implementation for User Story 2

- [X] T027 [US2] Implement `src/philreader/ingest/footnote_markers.py`: candidate detection, per-page matching against note blocks, separation, `FootnoteRef` records, and the `footnote_markers` entries for the extraction record (research R4; `data-model.md FootnoteRef.offset`, `FootnoteRef.note_block_id`) (makes T023 pass)
- [X] T028 [US2] Call marker separation from `src/philreader/ingest/cleanup.py` and `src/philreader/ingest/pdf_extract.py`; bump the extractor to 1.2.0 in `src/philreader/ingest/pdf_import.py`; store `extraction_records.footnote_markers` and `footnote_refs` rows (makes T024 pass; depends on T009, T027)
- [X] T029 [US2] Make the re-extract path in `src/philreader/ingest/pdf_import.py` and `src/philreader/server/routes_documents.py` keep existing renderings and carry block ids forward for the new extractor; add the "Update text structure" action when `extractor_version` is older than 1.2.0 (makes T025 pass)
- [X] T030 [US2] Change `src/philreader/static/js/pages.js` so a page break inside a paragraph is drawn as a non-text margin marker beside the line containing the offset, not an inline element; exclude it from text selection, copy, and sentence-hover mapping (research R5)
- [X] T031 [US2] Return `footnote_refs` in rows from `src/philreader/server/routes_reading.py` and draw them as superscript links from the list (not from the text) in `src/philreader/static/js/reader.js` (makes T026 pass)
- [X] T032 [P] [US2] Add a unit test `tests/unit/test_prompt_no_locators.py` that built render requests contain no page-marker or locator strings (research R5)

**Checkpoint**: US2 works on new imports and, through re-extraction, on old ones.

---

## Phase 5: User Story 3 - Repair damaged pages, with every correction recorded (Priority: P1)

**Goal**: one confirmed repair action produces a repaired source; every correction is recorded with confidence; uncertain spans stay as extracted; protected tokens and over-limit pages are never changed.

**Independent Test**: run repair on the damaged fixture with the fake client; compare against the answer key; verify uncertain spans, protected tokens, and the held page.

### Tests for User Story 3

- [X] T033 [P] [US3] Write `tests/unit/test_repair_validator.py`: proposal located exactly once in its sentence (or by `occurrence`), else uncertain; correction may not cross a sentence boundary; protected tokens are never changed (bracketed `[In-sein]`, Greek, hyphenated coinage `Being-present-at-hand-along-with`, glossary terms, recurring tokens `colo`, `diligo`); edit-size bound per `kind`; run-together fixes differ only by inserted spaces; a page over `repair.max_page_change` (default 15%) gets none applied and all proposals stored as held (`data-model.md Correction.held_for_review`, `Correction.note`); replacement is plain text (research R6) Also: a proposal that touches a page-break offset or a footnote-marker offset is applied only if it stays inside one sentence and leaves `footnote_refs` and page-break offsets valid after mapping; otherwise it is stored uncertain.
- [X] T034 [P] [US3] Write `tests/unit/test_repair_groups.py`: groups of consecutive damaged pages up to ~1,500 words with sentence labels; no page images in the request; glossary terms and the protected list are included; identical groups produce the same `request_hash` (cache hit, no second charge)
- [X] T035 [P] [US3] Write `tests/integration/test_repair_api.py`: `POST /api/documents/{id}/repair/estimate` then `POST …/repair` need one `estimate_id` for all damaged pages (`409 estimate_required` / `estimate_expired` otherwise); `409 not_damaged` and `409 unusable`; the job stream emits `repair_group`, `repair_job`, `unit_changed`; one retry on a malformed response then the group fails with a plain reason while others continue; confident corrections apply when their group finishes; a second run is free for cached groups; every model call is logged as `purpose = 'repair'`; the model client sees text only (SC-005 groundwork) Also: `pages: [one page]` gives its own estimate and repairs only that page ("Repair this page").
- [X] T036 [P] [US3] Create hand-authored synthetic recordings `tests/fixtures/recordings/repair_*.json` conforming to [contracts/repair-output.schema.json](contracts/repair-output.schema.json): confident fixes, an uncertain span with a suggestion, a proposal touching a protected token, an over-limit page, a malformed response

### Implementation for User Story 3

- [X] T037 [P] [US3] Write `profiles/philosophy/prompts/repair.md` with front-matter version: fix only clear OCR/typesetting damage; never normalize spelling, archaisms, hyphenation style, capitalization, or translation choices; leave foreign words, bracketed words, Greek, and coinages alone; report uncertain with a suggestion instead of fixing; bump `profiles/philosophy/profile.toml` and add a `[repair]` table (model family, fallbacks) per [contracts/repair-output.schema.json](contracts/repair-output.schema.json) (research R6; Principle X)
- [X] T038 [P] [US3] Implement `src/philreader/repair/groups.py` and `src/philreader/repair/request.py`: group building, protected-token list (recurring tokens, glossary, bracketed, non-Latin script, hyphenated coinages), request assembly, response schema (makes T034 pass)
- [X] T039 [US3] Implement `src/philreader/repair/validator.py`: locate quoted text, sentence-boundary rule, protected tokens, edit-size bound, page budget, plain-text check; return confident, uncertain, held, and dropped results (`data-model.md Correction.kind`, `Correction.confidence`, `Correction.held_for_review`) (makes T033 pass; depends on T038) Handle `data-model.md Correction.suggestion` (stored, never applied) and `Correction.sentence_id`.
- [X] T040 [US3] Implement `src/philreader/repair/cost.py` (repair estimate with range, groups, cached groups; reuse `src/philreader/render/cost.py` and `profiles/pricing.toml`) and `src/philreader/repair/run.py` (job: groups → call → one retry on malformed output → validate → store `repair_runs` and `corrections` with `provenance_call_id`; mark failed groups; record `held` pages; `data-model.md RepairRun.status`, `RepairRun.confirmed_at`, `Correction.provenance_call_id`) (depends on T010, T014, T038, T039)
- [X] T041 [US3] Add `POST /api/documents/{id}/repair/estimate`, `POST /api/documents/{id}/repair`, `GET /api/documents/{id}/repair/stream` to `src/philreader/server/routes_repair.py`; reuse the in-process job queue in `src/philreader/render/jobs.py`; no call without a valid confirmed estimate (makes T035 pass; depends on T040)
- [X] T042 [US3] Add the "Repair damaged pages" confirmation (estimate, one confirm) and progress line to `src/philreader/static/js/repair.js` and `src/philreader/static/css/reader.css`; open rows update on `unit_changed`; the reader can keep reading while it runs Also add the per-page "Repair this page" action on each listed page, with its own estimate and confirmation (spec FR-008).
- [X] T043 [P] [US3] Implement `uv run philreader eval --source-repair` in `src/philreader/cli.py` and `src/philreader/evaluation/source_repair_eval.py`: repairs `eval/source_repair/*.json` cases (generated by T002 from public-domain text, with answer keys), scores errors fixed and correct words changed per damage type, and writes `eval/results/` (research R10)
- [X] T044 [P] [US3] Generate and commit the answer-keyed cases in `eval/source_repair/` with a README stating they are synthetic damage of public-domain text; add an offline test `tests/unit/test_eval_source_repair_scoring.py` for the scoring logic (word-level fix rate, false-change rate, protected items untouched)
- [X] T045 [US3] Run `uv run philreader eval --source-repair` against the live model (costs money, needs the key; owner runs it), confirm ≥ 98% of word-level OCR errors fixed and < 0.5% of correct words changed (SC-004), and commit the results file in `eval/results/` with the `repair.md` and profile versions (Principle X)

**Checkpoint**: US3 works with the fake client offline; T045 is the live check.

---

## Phase 6: User Story 4 - See what was corrected (Priority: P1)

**Goal**: corrected spans are subtly marked, hover shows the original, a toggle shows the original extraction, uncertain spans are visibly marked.

**Independent Test**: seed corrections on a unit; verify marks, popover, `o` and `5` toggles, and keyboard navigation of marks.

### Tests for User Story 4

- [X] T046 [P] [US4] Write `tests/integration/test_reading_effective.py`: `GET /api/units/{id}` returns `source.text` (effective), `source.original_text`, `marks` with offsets into effective text, and `ai_generated: true` on model-proposed corrections; pasted-text documents return empty `marks`; the original is always recoverable (SC-005) Also: `footnote_refs` and `margin_locators` offsets are in effective-text coordinates, and the unit includes `stale_count`.
- [X] T047 [P] [US4] Extend `tests/ui/test_repair_view.py`: corrected spans have the muted underline and uncertain spans a stronger dashed mark with tint (WCAG AA checked); hover or focus shows "Original: wiH · AI-corrected · confident"; `o` swaps to the original extraction and back and persists; `5` hides marks; `]` and `[` move between marks; with marks off the repaired text reads clean; the popover is reachable by keyboard and `Esc` closes it

### Implementation for User Story 4

- [X] T048 [US4] Update `src/philreader/server/routes_reading.py` to use `src/philreader/repair/effective.py` for chunk text, sentence offsets, `marks`, `original_text`, and locator offsets in effective coordinates (makes T046 pass) Map `footnote_refs` and `margin_locators` offsets into effective coordinates too, and compute `stale_count`.
- [X] T049 [US4] Draw marks, the popover, and the original-extraction view in `src/philreader/static/js/reader.js` and `src/philreader/static/js/repair.js`; use `textContent` only; marks are non-text decorations over the effective text
- [X] T050 [US4] Add keys `o`, `5`, `]`, `[` in `src/philreader/static/js/keyboard.js` and persist `view.show_original`, `view.show_corrections` through `src/philreader/static/js/settings.js` (makes T047 pass; depends on T015)
- [X] T051 [P] [US4] Add mark, popover, and "Showing original extraction" styles (light and dark themes, WCAG AA) in `src/philreader/static/css/reader.css` and `src/philreader/static/css/themes.css`

**Checkpoint**: US4 shows every correction and uncertain span without changing any source text.

---

## Phase 7: User Story 5 - Rendering uses the repaired source and never repairs text (Priority: P1)

**Goal**: renderings are made from the effective text, record which text they used, never repair text, and become stale exactly when that text changes.

**Independent Test**: render a chunk with a correction; reject the correction; only renderings covering that span become stale; a rendering of a chunk with an uncertain span renders and carries the flag.

### Tests for User Story 5

- [X] T052 [P] [US5] Write `tests/integration/test_render_from_effective.py`: (an uncertain or unrepaired damaged span stays verbatim in the request; recorded readings of damage are built by feature 003, R12, not here) the request text is the effective chunk text; a rendering records `data-model.md rendering_versions.source_text_sha256`; rejecting or editing a correction makes only covering renderings stale; accepting an applied correction makes none stale; finishing a repair pass stales the renderings of changed chunks; a rendering made before this feature (NULL hash) is compared with the original chunk hash; an uncertain span stays verbatim in the request and the rendering is flagged `covers_uncertain` (SC-007) Also: resolving an uncertain span with an accepting or editing decision stales the rendering, while `leave` clears `covers_uncertain` without staling it (spec FR-016a); the unit reports `stale_count` (spec FR-017a).
- [X] T053 [P] [US5] Extend `tests/unit/test_prompt_building.py`: `render.md` and `render_sentence.md` now include the "do not silently correct" rule (never without a recorded, marked reading); the request is built from effective text; `request_hash` changes when effective text changes and not otherwise

### Implementation for User Story 5

- [X] T054 [US5] Change `src/philreader/render/prompts.py` and `src/philreader/render/chunk_render.py` to take input from `effective_chunk_text` and write `source_text_sha256` on each new `rendering_versions` row (makes T052's request and hash parts pass; depends on T012)
- [X] T055 [US5] Add the derived `stale` and `covers_uncertain` flags to rows in `src/philreader/server/routes_reading.py` (stale = effective chunk hash ≠ recorded hash; no stored flag); omit `term_occurrences` offsets when stale (research R8) Also return `stale_count` on the unit (number of stale renderings) for the header cue.
- [X] T056 [US5] Edit `profiles/philosophy/prompts/render.md` and `profiles/philosophy/prompts/render_sentence.md` to add the rule "do not silently correct or guess damaged words" (render_sentence.md: "render as written"; render.md: any reading of clearly damaged text must be reported, which 003 R12 builds, so until then render as written too); bump `profiles/philosophy/profile.toml` (research R9; Principle X)
- [ ] T057 [US5] **DEFERRED by the owner (2026-12-13). Do not run it, and do not treat it as blocking this feature.** Run it once, after feature 003 replaces the rendering instructions; that run covers this task and 001 T087. The damaged-text cases it names are not built yet. Re-run the 001 evaluation set plus the damaged-text cases with `uv run philreader eval`, confirm no drop against the previous threshold (≥ 95% clean), and commit the results in `eval/results/` in the same change as T056 (Principle X; owner runs it, live cost) Also assert the damaged-text cases find 0 renderings that repair a source error without a recorded correction (spec SC-007).
- [X] T058 [US5] Show the "stale" chip (with Regenerate) and the "covers uncertain source" chip (lists the spans) on row hover or focus only, in `src/philreader/static/js/reader.js` and `src/philreader/static/css/reader.css`; stale renderings keep sentence hover and hide term highlights Also add the unit-header cue "N renderings out of date · Regenerate" (hidden at 0) and a quiet muted style for stale rendering text (spec FR-017a), with a UI test in `tests/ui/test_repair_view.py`.

**Checkpoint**: US5 closes the silent-repair gap: every difference between extraction and rendered source is a recorded correction.

---

## Phase 8: User Story 6 - Review corrections (Priority: P2)

**Goal**: accept, reject, or edit single corrections, accept all on a page, and release held pages; decisions are never overwritten.

**Independent Test**: reject one, edit another, accept all on a page, re-run repair; the decisions survive and only text-changing decisions stale renderings.

### Tests for User Story 6

- [X] T059 [P] [US6] Extend `tests/integration/test_repair_api.py`: `POST /api/corrections/{id}/decision` for accept, reject, edit (needs `replacement` ≤ 500 chars), and leave; `accept-all` accepts applied corrections only and leaves uncertain spans and held pages alone; `release-held` applies a held page's proposals as reversible corrections; a second repair run discards proposals for decided spans (FR-018); responses list `stale_chunks` Also: `leave` clears the flag without staling; `release-held` creates accept decisions (author `reader`); `author` is `ai_suggestion` when a model suggestion is accepted; `replacement` over 500 characters is rejected (`data-model.md CorrectionDecision.replacement`).
- [X] T060 [P] [US6] Extend `tests/ui/test_repair_view.py`: the review panel lists a page's corrections with original beside replacement, kind, confidence, status; Accept / Reject / Edit / Leave as is work by mouse and by keys `a` / `x`; held pages show "Not applied" with "Apply them anyway"; closing the panel loses nothing; review is never required to read (SC-009) Also: "Leave as is" works on uncertain spans, accepted model suggestions stay labeled AI-generated, and "Leave the page as extracted" changes nothing.

### Implementation for User Story 6

- [X] T061 [US6] Add `POST /api/corrections/{id}/decision`, `POST /api/documents/{id}/pages/{file_index}/corrections/accept-all`, `POST …/corrections/release-held`, and `GET /api/documents/{id}/corrections` to `src/philreader/server/routes_repair.py`; validate input; return `stale_chunks` (makes T059 pass; depends on T010, T012) Enforce `data-model.md CorrectionDecision.replacement` (≤ 500 characters, required for `edit`) and set `CorrectionDecision.author` on the server.
- [X] T062 [US6] Build the review panel in `src/philreader/static/js/repair.js` and `src/philreader/static/js/panel.js`: opened from a mark, the banner, or a page marker; inline edit field labeled "Edited by you"; AI replacements labeled AI-generated; keys `a`/`x` (makes T060 pass) Label reader-typed text "Edited by you" (author `reader`) and accepted suggestions AI-generated (author `ai_suggestion`).

**Checkpoint**: US6 gives the reader full control, optionally.

---

## Phase 9: User Story 7 - Show the printed page (Priority: P2)

**Goal**: paragraphs show printed page numbers (read from headers and footers before they are stripped) and marginal pagination; the file index is a labeled fallback only.

**Independent Test**: import PDFs that print page numbers and one that does not; verify the printed numbers, `H. 54` in the margin, and the labeled fallback.

### Tests for User Story 7

- [X] T063 [P] [US7] Extend `tests/unit/test_pagelabels.py`: OCR-damaged folios (`1 34`, `l34`, `I34`, `S1`, roman look-alikes) are normalized; a constant offset is accepted when 5 of 8 pages agree and gaps are filled; no determinable numbering falls back to `file_index` with the labeled "PDF p. N"; ≥ 95% of paragraphs in the damaged-OCR fixture get a printed page (SC-006)
- [X] T064 [P] [US7] Extend `tests/unit/test_extract_structure.py` and `tests/unit/test_locators.py`: a lone number in the outer margin (`H. 54`) becomes a `margin_locators` row and is absent from body text; `margin_number` entries stay in `removed_elements`
- [X] T065 [P] [US7] Extend `tests/ui/test_repair_view.py`: the margin shows the printed page and marginal pagination at the right line, with its own muted style; with no printed numbers the margin reads "PDF p. N" labeled as the file page

### Implementation for User Story 7

- [X] T066 [US7] Make folio inference OCR-tolerant in `src/philreader/ingest/pagelabels.py` (research R7) (makes T063 pass)
- [X] T067 [US7] Keep marginal numbers as locators: change `src/philreader/ingest/cleanup.py` and `src/philreader/ingest/locators.py` to emit `margin_locators` rows (`data-model.md MarginLocator.display`, `MarginLocator.offset`) and insert them in `src/philreader/ingest/pdf_import.py` (makes T064 pass; depends on T009)
- [X] T068 [US7] Return `margin_locators` in rows from `src/philreader/server/routes_reading.py` and draw them in the margin in `src/philreader/static/js/pages.js` (makes T065 pass); add printed-page coverage to `QualityReport.structure` in `src/philreader/ingest/quality.py`

**Checkpoint**: US7 gives printed-page locators and marginal pagination.

---

## Phase 10: Polish & Cross-Cutting Concerns

- [X] T069 [P] Extend `tests/unit/test_no_innerhtml.py` and `tests/unit/test_no_outbound.py` to cover `repair.js`, `pages.js` changes, and the repair server code (no `innerHTML`; no outbound call except the provider; no image bytes in repair requests)
- [X] T070 [P] Add `tests/unit/test_secrets_redaction.py` cases for repair recordings (no key or credential in `tests/fixtures/recordings/repair_*.json`)
- [X] T071 [P] Add `tests/local/test_local_scan.py` (marked `local`, skipped without `tests/fixtures/local/`): repeats SC-001–SC-006 on the reader's own scan against a hand-corrected sample
- [X] T072 Verify performance goals from [plan.md](plan.md): score a 600-page fixture in under 5 s, open a repaired 150-chunk unit in under 1 s, effective text for a unit under 100 ms; add a test or timing note in `tests/integration/test_repair_perf.py`
- [X] T073 [P] Update `README.md` with quality banner, repair, review, keys `o` `5` `[` `]`, and the live `eval --source-repair` command; add one-line pointers from `specs/001-side-by-side-reader/contracts/http-api.md` and `specs/001-side-by-side-reader/data-model.md` to the 002 additions
- [X] T074 Run the whole [quickstart.md](quickstart.md) validation (offline checks, manual walkthrough, success criteria map) and record the result in `specs/002-source-repair/checklists/requirements.md` notes
- [X] T075 Review the diff against constitution 2.0.0 (Principles II, III, IV, VI, VII, X, XII) and confirm no copyrighted text, secret, or unscrubbed recording was added (workflow gate)

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)**: no dependencies; T004 needs T002.
- **Foundational (Phase 2)**: needs Setup. Blocks all user stories. Within it: tests (T005–T008) first; T009 before T010, T011, T013; T010 before T012.
- **US1 (Phase 3)**: needs Phase 2. Independent of every other story. This is the MVP.
- **US2 (Phase 4)**: needs Phase 2 (T009 for `footnote_refs`). Independent of US1 except that US1's quality report shows the footnote-link counts once both exist.
- **US3 (Phase 5)**: needs Phase 2 and US1 (it repairs the pages that US1 marks damaged). Its validator and request tests need no UI.
- **US4 (Phase 6)**: needs Phase 2; its tests can seed corrections directly, so it does not wait for US3.
- **US5 (Phase 7)**: needs Phase 2 and the effective text from T012. It does not need US3 to be complete; use seeded corrections.
- **US6 (Phase 8)**: needs US3 (corrections to decide on) and US4 (marks to open the panel from).
- **US7 (Phase 9)**: needs Phase 2 only (T009); independent of US3–US6.
- **Polish (Phase 10)**: after the stories it checks.

### Story completion order

Phase 1 → Phase 2 → US1 (MVP) → then US2, US4, US5, and US7 can proceed in parallel → US3 → US6 → Polish. If working alone, a sensible order is US1, US2, US3, US4, US5, US6, US7.

### Within each story

Tests first and failing → repositories and pure logic → API routes → UI. T045 and T057 are live, owner-run steps that cost money and need the API key; the offline suite does not depend on them.

## Parallel Opportunities

- Phase 1: T001, T002, T003 together.
- Phase 2 tests: T005, T006, T007, T008 together; T010, T011, T014, T015 together once T009 is done.
- US1: T016 and T017 together; T021 alongside T018.
- US2: T023, T024, T025, T026 together; T032 any time.
- US3: T033, T034, T035, T036 together; T037, T038 together; T043 and T044 together.
- US4: T046, T047 together; T051 alongside T049.
- US5: T052, T053 together.
- US6: T059, T060 together.
- US7: T063, T064, T065 together.
- Polish: T069, T070, T071, T073 together.

### Example: User Story 3 tests together

```text
Task: "Write tests/unit/test_repair_validator.py"
Task: "Write tests/unit/test_repair_groups.py"
Task: "Write tests/integration/test_repair_api.py"
Task: "Create tests/fixtures/recordings/repair_*.json"
```

## Implementation Strategy

### MVP first (US1 only)

1. Phase 1 and Phase 2.
2. Phase 3 (US1): the reader can see whether a document is clean, damaged, or unusable, with no cost and no model call.
3. Stop and validate with the fixtures.

### Incremental delivery

1. Add US2: the structural cleanup (no markers in text, footnotes linked) helps every document, damaged or not.
2. Add US3 and US4 together for the first usable repair: repair, and see what it changed.
3. Add US5 so renderings use the repaired text and stop silently fixing source.
4. Add US6 (review) and US7 (printed pages) as the P2 stories.
5. T045 (live evaluation) gates the prompt and profile changes from merging. T057 is deferred by the owner until after feature 003 (a knowing exception to Principle X).

## Notes

- [P] tasks touch different files and have no dependency on an unfinished task.
- Keep sentence structure fixed: no task may change `source_sentences` or `blocks.text` after import (Principle II).
- No task makes a model call except the repair job (T040/T041) and the live evaluations (T045, T057); scoring and marker cleanup stay free.
- Reading must never be blocked by review (FR-016b): every banner, prompt, and panel is dismissible and non-modal.
- Commit after each task or logical group; the owner runs the live tasks.
