---

description: "Task list for Enforce Rendering Quality"
---

# Tasks: Enforce Rendering Quality

**Input**: Design documents from `specs/003-rendering-quality/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md). Features 001 and 002 are implemented and merged into `main` (through commit `9881f5a`), which this branch is on. Their full evaluation runs were deferred until after this feature (T063).

**Tests**: Included. Constitution Principle XI requires failing tests **before** implementation of term matching, validation, and caching; other behavior is tested first too because the reader sees it. The default test run is offline.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel with other [P] tasks of the same phase (different files, no unfinished dependency)
- **[Story]**: US1–US7, from spec.md
- Constrained fields are cited as `data-model.md Entity.field`

### What `main` changes for every task

- Requests are built from the **effective text** (`UnitContext.block_text`, `.sentence_text`, `.chunk_text`). Since `9881f5a`, `ChunkContext` carries it too and `original_span` maps back; stored term offsets stay in **original** coordinates, and `repair.effective.localize_terms` converts them for the reading view.
- Migration `0004` is in, so `0005` is next. `model_calls` is not touched.
- Profile is `1.2.0`; `render.md` and `render_sentence.md` are `1.1.0`. The extractor is `philreader-extract 1.3.0`.
- Keys `o`, `5`, `a`, `x`, `{`, `}` are taken by 002; `[` `]` remain version keys; `6`, `7`, and `i` are free.
- A reader UI module hooks in through `extensions` in `static/js/reader.js` and must be added to the import list in `renderReader`.

---

## Phase 1: Setup

- [ ] T001 [P] Create `eval/rendering_cases/README.md` saying only public-domain or synthetic cases are committed, and that the §12 case (YAML) lives in `tests/fixtures/local/eval/` (already git-ignored by `.gitignore`) (FR-015, Principle VI)
- [ ] T002 [P] Add `pyyaml` to `pyproject.toml` (`uv add pyyaml`) and create `profiles/philosophy/confusables.yaml` in the format of research R4 with phenomenal↔phenomenological, ontical↔ontological, existential↔existentiell, categorial↔categorical, Being↔being (`case_sensitive`), primordial↔original, each side including inflected forms (FR-007)
- [ ] T003 [P] Add synthetic check fixtures `tests/fixtures/checks/*.json`: public-domain or invented source sentences, each with a light copyedit, a real rewording, a neighboring-term swap (including categorial→categorical), a capitalization change, and a dropped coinage, each labeled with the expected flags (FR-018)

---

## Phase 2: Foundational (blocking prerequisites)

### Tests first

- [ ] T004 [P] Write `tests/unit/test_protected.py`: glossary forms, hyphenated coinages (three or more parts, a capitalized part, or a glossary form; `well-known` is not one), capitalized terms (not sentence-initial, not `I`), bracketed and non-Latin words, words overlapping a given uncertain span excluded (research R4; plan "Shared protected-token module")
- [ ] T005 [P] Write `tests/unit/test_annotations.py`: `glosses`, `readings`, `ambiguities`, `ordinary_sense`, and `not_foreign` resolve to offsets and entry ids; a `reading` whose `source` is not in the source sentence is dropped; a bad span, unknown entry, or over-long gloss is dropped without failing alignment, and a dropped `reading` is returned as unplaced; output without these arrays still validates
- [ ] T006 [P] Write `tests/unit/test_migration_0005.py` (pattern of `test_migration_0004.py`): applies after `0004` on a database with 001 and 002 data; existing glossary versions read `kind = 'term'`; new tables refuse UPDATE and DELETE outside document deletion; migration numbers are contiguous from 1; add the new tables to `tests/unit/test_db_immutability.py`
- [ ] T007 [P] Write `tests/unit/test_quality_repo.py`: insert and read quality records and annotations; one row per `(rendering_version_id, checker_version)`; `delete_document` removes both and keeps `model_calls`
- [ ] T008 [P] Write `tests/unit/test_feedback.py`: flags derive from the parts; feedback names each failure (score and threshold, copied phrases, missing words, expected and found terms, unmarked readings) and tells the model to add no examples, critique, or content (FR-017)

### Implementation

- [ ] T009 Implement `src/philreader/glossary/protected.py`: pure functions returning the categories in plan "Shared protected-token module", with no imports from `repair/`, `ingest/`, `render/`, or `db/` (makes T004 pass)
- [ ] T010 Write `src/philreader/db/migrations/0005_rendering_quality.sql`: add `data-model.md GlossaryEntryVersion.kind`, `GlossaryEntryVersion.confusable_with`, and `ExtractedBlock.italics`; create `rendering_annotations` (`data-model.md RenderingAnnotation.kind`, `.entry_version_id`, `.source_sentence_id`, `.rendered_sentence_id`, `.r_start`, `.r_end`, `.word`, `.gloss`, `.id`, `.rendering_version_id`) and `rendering_quality` (`data-model.md RenderingQuality.checker_version`, `.quality`, `.id`, `.rendering_version_id`, `.created_at`), with update and delete guards as in `0003_document_deletion.sql` (makes T006 pass)
- [ ] T011 Implement `src/philreader/db/repo/quality_checks.py`: insert and read quality records and annotations (`repo/quality.py` is 002's page scoring) (makes T007's repo cases pass; depends on T010)
- [ ] T012 Add both new tables to `_DELETES` in `src/philreader/db/repo/documents.py`, before `rendered_sentences`, `rendering_versions`, and `glossary_entry_versions`, which they reference (makes T007 pass; depends on T010)
- [ ] T013 Resolve `glosses`, `readings`, `ambiguities`, `ordinary_sense`, and `not_foreign` in `src/philreader/render/alignment.py` and `src/philreader/render/terms.py` into the validation result, per `data-model.md RenderingAnnotation.gloss` and `.kind`; every `source` string is matched with `ChunkContext.sentence_text` (the effective text), as `resolve_terms` does; dropped annotations are logged (makes T005 pass)
- [ ] T014 [P] Create `src/philreader/checks/__init__.py` and `src/philreader/checks/feedback.py`: the quality-record type, flag derivation (`data-model.md RenderingQuality.quality`, field `flags`), and feedback text (makes T008 pass)
- [ ] T015 [P] Add `profiles/philosophy/prompts/render_output.md` (only what to put in each output field, per [contracts/rendering-output.schema.json](contracts/rendering-output.schema.json); the same fields apply to single-sentence requests, for the replacement sentences only; no style rules) and `profiles/philosophy/prompts/render_feedback.md` (retry request with a `{{problems}}` slot and the FR-017 rule), each with front-matter version (research R5, R8)

- [X] T066 Fix source matching for corrected text: done on `main` by `9881f5a` (`ChunkContext` holds the effective text and an offset map; `resolve_terms` stores original offsets), tested in `tests/integration/test_render_from_effective.py` and `test_term_offsets_after_repair.py`

**Checkpoint**: protected extraction, annotations, and storage work, and term matching reads the text the model was sent. Nothing changes in the running app yet.

---

## Phase 3: User Story 1 - Reject near-copies (Priority: P1) 🎯 MVP

**Goal**: a near-copy is retried once with feedback, then flagged; both attempts are kept.

**Independent Test**: with the fake client, return a light copyedit twice and see one retry, two versions, and a flag; return a real rewording and see neither.

### Tests

- [ ] T016 [P] [US1] Write `tests/unit/test_overlap.py`: share of the rendering's word trigrams found in the source paragraph; lowercased, punctuation stripped, each protected term one token; a row that is part of a split paragraph is compared with the whole paragraph; above 0.70 fails, 0.70 passes; both waivers; length ratio; labeled pairs from T003 fall on the right side (research R1)
- [ ] T017 [P] [US1] Write `tests/integration/test_quality_retry.py` covering every branch of data-model "State of a row": one retry only and only for failing rows of a batch; versions linked by `based_on_version_id`; retry logged as `render_repair` / `render_feedback`; an identical rerun is served from cache; a failed call leaves the first version flagged `unverified`; a row is not marked ready before its outcome; sentence regeneration retries only for failures in the new sentences; the source compared is the effective text, and both versions record `source_text_sha256`
- [ ] T018 [P] [US1] Extend `tests/unit/test_cost_estimate.py`: estimates include the retry allowance (`mid` half, `high` all) for unit and single-row estimates (FR-013, research R7)

### Implementation

- [ ] T019 [US1] Implement `src/philreader/checks/overlap.py` (`data-model.md RenderingQuality.quality`, fields `overlap`, `waiver`, `length_ratio`) (makes T016 pass; depends on T009)
- [ ] T020 [US1] Add the retry allowance to `src/philreader/render/cost.py` and `single_chunk_estimate` in `src/philreader/server/routes_rendering.py` (makes T018 pass)
- [ ] T021 [US1] Write `tests/integration/test_settings_checks.py` first, then add `checks_overlap_threshold` (data-model "Settings": default 0.70) to `src/philreader/server/routes_settings.py` and `src/philreader/db/repo/settings.py`
- [ ] T022 [US1] Implement `src/philreader/checks/run.py`: check one validated version against `UnitContext.block_text` of its whole paragraph and `UnitContext.sentence_text` of its aligned sentences; take uncertain spans from `repair.effective.effective_block(...).marks`; combine overlap (more checks join in US2–US4), and write `data-model.md RenderingQuality.quality` with `overlap_threshold`, `covers_uncertain`, and `inputs` (including `instructions_version`, null until `render_philosophy.md` is in) and `RenderingQuality.checker_version` (depends on T011, T014, T019)
- [ ] T023 [US1] Update `src/philreader/render/schemas/rendering-output.json` from [the contract](contracts/rendering-output.schema.json) (it must pass `tests/unit/test_output_schemas.py`: the API rejects length and count keywords); in `src/philreader/render/prompts.py` append `render_output.md` to the render and render_sentence system prompts, record its version in `input_hashes`, and build the feedback request for chosen chunks; bump `profiles/philosophy/profile.toml` to 1.3.0; re-key recordings with `uv run python -m tests.fixtures.rehash` (research R5, R8; depends on T015)
- [ ] T024 [US1] Add the check → one retry → choose shown version flow to `src/philreader/render/chunk_render.py` for batch rendering and sentence regeneration, and store annotations in the version's transaction in `src/philreader/db/repo/renderings.py`; sentence regeneration keeps the annotations of untouched sentences and takes new ones only for the replacement, as `validate_sentence_output` does for terms, with a case in `test_quality_retry.py` (makes T017 pass; depends on T013, T022, T023)
- [ ] T025 [US1] Write `tests/integration/test_checks_api.py` for `quality` on `shown_version`, then add it to `src/philreader/server/routes_reading.py` per [contracts/http-api.md](contracts/http-api.md) (depends on T022)
- [ ] T026 [US1] Write `tests/ui/test_checks_view.py` (flag part) first, then create `src/philreader/static/js/checks.js` with the margin flag (through `decorateMarginCell`, beside the page locators; shape not color alone, distinct from 002's marks and stale chip, wording on hover or focus, WCAG AA, nothing on clean rows, toggled by key `7` with `overlays.flags` added to `src/philreader/server/routes_settings.py`), added to the import list in `src/philreader/static/js/reader.js`, styled in `src/philreader/static/css/reader.css` per [contracts/ui-checks.md](contracts/ui-checks.md) (FR-010, SC-008; depends on T025)
- [ ] T027 [US1] Switch paragraph rendering to the owner's `profiles/philosophy/prompts/render_philosophy.md`: use it in place of `render.md` in `src/philreader/render/prompts.py`, `render/cost.py`, `server/routes_rendering.py`, and the prompt list in `evaluation/runner.py`; record `data-model.md RenderingQuality.quality` `inputs.instructions_version` and the same key in `input_hashes`. Test first in `tests/unit/test_prompt_building.py`: `render_philosophy.md` has the Terms and Alignment rules, asks for no glosses or notes inside the sentence text, and requires every reading of damaged text to be reported and so does `render_sentence.md` (this replaces the "Do not silently correct" assertion for both); in `render_sentence.md`, replace rule 5 with the reported-reading rule, set `output_schema` to `rendering-output/2`, add the three ambiguity conditions of FR-022 to it, and bump its version; delete `render.md`, bump `profile.toml`, re-key recordings (depends on T023)

**Checkpoint (MVP)**: near-copies can no longer look like renderings.

---

## Phase 4: User Story 2 - Gloss technical terms and foreign words (Priority: P1)

**Goal**: terms and foreign words are glossed at first occurrence per paragraph; a missing gloss is retried then flagged.

**Independent Test**: render a paragraph with "existentiale", "facticity", "colo", "bei"; each is glossed once; remove one gloss and see the flag.

- [ ] T028 [P] [US2] Write `tests/unit/test_gloss_check.py`: every row whose source contains an active term needs it kept and a non-empty entry gloss attached; each foreign candidate must be kept and glossed (glossary gloss first, else annotation) or declared `not_foreign`; a glossary foreign word cannot be declared away; no parenthetical is looked for in the text; only the first gloss per paragraph is displayed across rows; a term found only in a heading or footnote, and an inflected surface form, are covered; an entry with an empty gloss is listed, not missing
- [ ] T029 [US2] Implement `src/philreader/checks/glosses.py` (`data-model.md RenderingQuality.quality`, fields `missing_glosses`, `not_foreign`, `unglossed_entries`) (makes T028 pass; depends on T009)
- [ ] T030 [P] [US2] Vendor `src/philreader/glossary/english_words.txt` from SCOWL (US and British spellings, inflected forms) with `english_words.README.md` giving the source, version, and licence (research R10)
- [ ] T031 [P] [US2] Write `tests/unit/test_foreign_words.py`: candidates from bracketed spans, italic phrases, words not in the English list (capitalized mid-sentence words skipped unless bracketed or italic), non-Latin script, and glossary `foreign` entries; "colo", "habito", "diligo", "innan", "bei" are found; spans over five words and all-digit spans ignored (FR-003)
- [ ] T032 [US2] Implement `src/philreader/checks/foreign.py` taking text, italic phrases, and glossary entries (makes T031 pass; depends on T009, T030)
- [ ] T033 [US2] Add the foreign-word and gloss checks to `src/philreader/checks/run.py`, list the candidates in the request block in `src/philreader/render/prompts.py`, implement the reading check in `src/philreader/checks/readings.py` (`data-model.md RenderingQuality.quality`, field `unreported_reading`, flag `unmarked_reading`; research R12), test first in `tests/unit/test_reading_check.py` (unreported and unplaced readings flag; a kept word or a trailing footnote marker does not), and add retry cases for both in `tests/integration/test_quality_retry.py` (FR-005, FR-008, FR-021; depends on T024, T029, T032)
- [ ] T034 [US2] Extend `tests/unit/test_user_edit.py`, then carry annotations across reader edits in `src/philreader/render/edits.py` where the word still occurs (depends on T011, T024)
- [ ] T035 [US2] Return `glosses` (first per paragraph, with `source`), `readings`, and `ambiguities` (FR-021, FR-022) in `src/philreader/server/routes_reading.py`, building glossary glosses before stale rows have their `terms` cleared so those rows keep them, and returning the same fields from all three places a version is sent (`row_payload`, `relative_detail` in `render/chunk_render.py`, `chunk_relative` in `server/routes_rendering.py`), test first in `tests/integration/test_checks_api.py` (FR-011; depends on T025, T029)
- [ ] T036 [US2] Extend `tests/ui/test_checks_view.py`, then draw glosses, ambiguity notes, and reading marks in `src/philreader/static/js/checks.js` and `reader.css` per [contracts/ui-checks.md](contracts/ui-checks.md) (muted, labeled, unselectable, left out of copy; reading marks follow 002's `5` toggle; ambiguity notes are labeled "AI-generated interpretation"), register key `6` there, and add `overlays.glosses` to `src/philreader/server/routes_settings.py` (depends on T026, T035)
- [ ] T037 [P] [US2] Write `tests/unit/test_italics.py` with an italic PDF added to `tests/fixtures/make_pdfs.py`: italic phrases are recorded per block, survive hyphenation joins and footnote-marker removal, and are empty for pasted text and non-italic scans; re-extracting a document whose only difference is italics reports a change
- [ ] T038 [US2] Record `data-model.md ExtractedBlock.italics` in `src/philreader/ingest/pdf_extract.py`; store and decode it in `insert_extracted_blocks` and `extracted_blocks` (`db/repo/documents.py`); bump the extractor to **1.4.0**; include italics in `_block_signature` in `ingest/pdf_import.py`, or re-extraction reports "nothing changed"; offer "Update text structure" below 1.4 with matching wording in `static/js/library.js` (`structureIsOld`); have `checks/run.py` pass the phrases of the rendering's block to `checks/foreign.py` (makes T037 pass; depends on T010, T032, T033)

**Checkpoint**: technical terms and listed foreign words are explained in place.

---

## Phase 5: User Story 3 - Gloss special senses of ordinary words (Priority: P1)

**Goal**: special-sense words are glossed or declared ordinary.

**Independent Test**: mark "world" special sense; a technical use is glossed, an ordinary use is declared, silence is flagged.

- [ ] T039 [P] [US3] Extend `tests/unit/test_gloss_check.py`: a `special_sense` entry is satisfied by a gloss or an `ordinary_sense` declaration, not by silence; a declared ordinary use also needs no verbatim form (research R3)
- [ ] T040 [US3] Handle `special_sense` in `src/philreader/checks/glosses.py` (`data-model.md RenderingQuality.quality`, field `ordinary_sense`) (makes T039 pass; depends on T029)
- [ ] T041 [P] [US3] Extend `tests/unit/test_glossary_precedence.py` and `tests/integration/test_glossary_api.py`: `kind` and `confusable_with` round-trip; the pre-read never overwrites a reader's values
- [ ] T042 [US3] Add `data-model.md GlossaryEntryVersion.kind` and `GlossaryEntryVersion.confusable_with` (each word ≤ 80 characters) to `src/philreader/db/repo/glossary.py`, `src/philreader/glossary/service.py`, and `src/philreader/server/routes_glossary.py` (makes T041 pass; depends on T010)
- [ ] T043 [US3] Have the pre-read propose `kind`: edit `profiles/philosophy/prompts/preread.md` and `src/philreader/render/schemas/preread-output.json`, merge it in `src/philreader/glossary/service.py`, bump `profile.toml`, re-key recordings (depends on T042)
- [ ] T044 [US3] Add the kind choice and "Must not be replaced by" field to the glossary panel in `src/philreader/static/js/panel.js`, with a UI case in `tests/ui/test_terms_panel.py` first (depends on T042)

**Checkpoint**: ordinary-looking words used technically are explained.

---

## Phase 6: User Story 4 - Protect terms from silent substitution (Priority: P1)

**Goal**: substitutions, case changes, and dropped coinages are detected, retried once, and flagged.

**Independent Test**: feed each neighbor pair and "Being"/"being"; every one is caught.

- [ ] T045 [P] [US4] Write `tests/unit/test_term_check.py`: the three rules of research R4 per rendered sentence against its aligned source; every pair in FR-007 plus a reader-added one; "Being-present-at-hand" → "being present-at-hand"; a passage using both "Being" and "being" still catches a swap; sentence-initial capitals allowed; inflected surface forms and terms found only in a heading or footnote; no violation from a word in an uncertain span
- [ ] T046 [US4] Implement `src/philreader/checks/terms.py`, reading `confusables.yaml` through `src/philreader/render/profiles.py` (`data-model.md RenderingQuality.quality`, field `violations`) (makes T045 pass; depends on T002, T009)
- [ ] T047 [US4] Add the term check to `src/philreader/checks/run.py`, include the confusables hash in `inputs`, and add retry cases to `tests/integration/test_quality_retry.py` (FR-008; depends on T024, T046)
- [ ] T048 [US4] Move the protected-token predicates (`_non_latin`, the hyphenated-coinage pattern) from `src/philreader/repair/validator.py` into `src/philreader/glossary/protected.py` and import them back; repair's selection (`repair/cost.py` `protected_set`) does not change, and `tests/unit/test_repair_validator.py` and `test_repair_groups.py` pass unchanged (depends on T009)

**Checkpoint**: all four checks run on every new rendering.

---

## Phase 7: User Story 5 - See check results on request (Priority: P2)

**Goal**: a row's results are one key away and hidden otherwise.

**Independent Test**: open results for a flagged and a clean row.

- [ ] T049 [P] [US5] Extend `tests/integration/test_checks_api.py` with `GET /api/versions/{id}/quality` (all fields, term names resolved, attempts, `404`), then add it to `src/philreader/server/routes_rendering.py` (depends on T011)
- [ ] T050 [US5] Extend `tests/ui/test_checks_view.py`, then add the results side panel (including unmarked readings and entries with no gloss text), key `i`, and a "Check results" row-menu item in `src/philreader/static/js/checks.js` and `src/philreader/static/js/row-menu.js`; nothing shows until asked (FR-010; depends on T026, T049)

---

## Phase 8: User Story 6 - Evaluate on the §12 case (Priority: P2)

**Goal**: a repeatable score per paragraph and overall.

**Independent Test**: run it on a synthetic case offline; run it on §12 live; `git ls-files` shows no case text.

- [ ] T051 [P] [US6] Write `tests/unit/test_rendering_eval.py`: YAML cases with `required_glosses` and `forbidden_substitutions` load from both folders (paths with spaces and non-ASCII names) and validate against [contracts/eval-case.schema.json](contracts/eval-case.schema.json); deterministic scores; a claim is kept only if both judges say so; the report scores each paragraph and overall, with the median overlap; case glossary entries count as locked; written results contain no passage or rendering text; a case that renders nothing fails, not passes
- [ ] T052 [US6] Implement YAML case loading (`safe_load`) and scoring per paragraph and overall (including median overlap), with a case's glossary entries added as the reader's own, and the report in `src/philreader/evaluation/rendering_eval.py` and the claim rubric `eval/rubric_claims.md`, reusing `evaluation/judges.py` (makes T051 pass; depends on T019, T029, T046)
- [ ] T053 [P] [US6] Add two or more committed `*.yaml` cases in `eval/rendering_cases/` from public-domain text covering claims, terms, foreign words, and forbidden substitutions
- [ ] T054 [US6] In `src/philreader/evaluation/runner.py`, grade the shown version, not the first AI version, with a case in `tests/integration/test_eval_runner.py` (the graders already get the effective text, since `9881f5a`) (research R9)
- [ ] T065 [US6] Build the damaged-text cases 002 T057 names but 002 did not build: public-domain passages in `eval/damaged/` with damage left in the effective text, each listing the damaged words; test first in `tests/integration/test_eval_runner.py`, then have `uv run philreader eval` render them and fail any rendering, including the evaluation's sentence regenerations, that changes a damaged word without a recorded reading or correction (002 SC-007; depends on T024, T027)
- [ ] T055 [US6] Add `uv run philreader eval --rendering [--case PATH]` in `src/philreader/cli.py` and `src/philreader/evaluation/cli.py`, dispatched like `--source-repair`: estimate and confirm, render through the live pipeline, write `eval/results/rendering/` (depends on T024, T033, T047, T052)

---

## Phase 9: User Story 7 - Catch up older renderings (Priority: P2)

**Goal**: stored renderings are checked on open, and failing rows can be rendered again in one confirmed action.

**Independent Test**: open a chapter with stored near-copies; flags appear with no model call; confirm the offer and only those rows render.

- [ ] T056 [P] [US7] Write `tests/integration/test_rerender_failed.py`: open checks unchecked non-stale versions with the model client forbidden; stale rows are not checked or offered; reader edits and already-retried versions are excluded; estimate then confirm (`409` otherwise); one call per row; versions kept
- [ ] T057 [US7] Add the catch-up to `src/philreader/checks/run.py` (stale = recorded `source_text_sha256`, or the chunk's `text_sha256`, differs from `UnitContext.chunk_text_sha`), call it from `unit_payload` in `src/philreader/server/routes_reading.py`, and return `failed_count` (FR-019; depends on T025, T033, T047)
- [ ] T058 [US7] Add `POST /api/units/{id}/rerender-failed/estimate` and `…/rerender-failed` in `src/philreader/server/routes_rendering.py`, running through `src/philreader/render/jobs.py` with the stored version as the prior output (FR-020; makes T056 pass; depends on T024, T057)
- [ ] T059 [US7] Extend `tests/ui/test_checks_view.py`, then add the dismissible header line and estimate dialog in `src/philreader/static/js/checks.js`; it sits beside 002's `.stale-cue` line (`static/js/marks.js`) as a separate line without blocking reading (depends on T058)

---

## Phase 10: Polish & Cross-Cutting Concerns

- [ ] T060 [P] Extend `tests/unit/test_no_innerhtml.py` for `checks.js`, and `tests/ui/test_keyboard_and_contrast.py` for keys `6`, `7`, `i`, gloss and flag contrast in both themes
- [ ] T061 [P] Add `tests/integration/test_checks_perf.py`: one check under 20 ms; 150-row catch-up under 1 s
- [ ] T062 [P] Document flags, glosses, keys, and `eval --rendering` in `README.md`; add one-line pointers from the 001 contracts and data model to this feature
- [ ] T063 Owner runs the single deferred evaluation on the combined prompts (live cost; needs the §12 case in `tests/fixtures/local/eval/`): `uv run philreader eval seed`, `uv run philreader eval`, `uv run philreader eval --rendering`. Gates pass and every clean share is at least 95 %; tune the threshold default if needed; commit the results with the prompt changes and tick 001 T087, T105, T122 and 002 T057, which this run covers. This feature is not merged to `main` before this task (Principle X; SC-001–SC-007; 002 SC-007; depends on T055, T065)
- [ ] T064 Run [quickstart.md](quickstart.md), then review the diff against constitution 2.0.0 and confirm no copyrighted text or secret was added (the example translation in `render_philosophy.md` is AI-generated: `profiles/philosophy/SOURCES.md`)

---

## Dependencies & Execution Order

### Phases

- Setup → Foundational → user stories. US1 builds the check-and-retry flow that US2–US4 plug into and US7 reuses.
- The pure parts of US1–US4 and US6 do not depend on each other.
- US5 needs US1's stored results. US7 needs US1–US4. US6's live command needs US1, US2, US4.

### Order set by shared files

- T013 → T024: annotations resolve before retries build on them.
- `checks/run.py` (T022, T033, T038, T047, T057) is edited in sequence.
- `routes_reading.py` (T025, T035, T057) and `render/prompts.py` (T023, T027, T033) are edited in sequence.

## Parallel Opportunities

- First, in parallel: the Setup tasks, T015, T030; then the tests T004, T005, T006, T007, T008, T016, T028, T031, T045, T051.
- US1: T016–T018. US3: T039, T041. US6: T051, T053. Polish: T060, T061, T062.

## Implementation Strategy

1. Setup, then the pure modules and their tests (protected, overlap, glosses, foreign words, terms, feedback, annotations, eval scoring).
2. Migration, repositories, settings, glossary kinds.
3. Wire the pipeline: T024 and T027 complete the MVP on the owner's instructions.
4. US2–US4 checks, then US5 and US7, then italic capture.
5. Last: the damaged-text cases, then the owner's one evaluation run (T063), then merge.

Commit after each task or small group. Only the owner runs live, paid commands.
