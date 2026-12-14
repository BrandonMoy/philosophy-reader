---

description: "Task list for the Side-by-Side Reader (first version of Philosophy Reader)"
---

# Tasks: Side-by-Side Reader

**Input**: Design documents from `specs/001-side-by-side-reader/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. Constitution Principle XI (and plan.md's Constitution Check row XI) requires failing tests **before** the implementation of `ingest/`, `segment/`, `render/alignment.py`, `render/terms.py`, `render/cache.py`, and the deterministic evaluation logic. The plan also requires Playwright UI tests for layout, hover latency, keyboard, focus mode, toggles, and contrast. All tests run offline under `uv run pytest`; model output comes from hand-authored synthetic recordings replayed by `FakeModelClient`.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: The user story the task belongs to (US1–US7)
- Constrained fields are cited as `data-model.md` `Entity.field`; the constraint itself lives there and is not restated unless a task narrows it.

## Path Conventions

Single Python project, `src/` layout, per [plan.md § Project Structure](plan.md): `src/philreader/`, `profiles/`, `eval/`, `tests/` at the repository root. Static UI under `src/philreader/static/` (no build step).

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [X] T001 Create and switch to the branch `001-side-by-side-reader` (all work stays on it; it is merged to `main` only after T087 commits the first evaluation results, per Principle X), then create `pyproject.toml` (uv project, Python 3.13, `src/` layout, console script `philreader = "philreader.cli:main"`) with dependencies fastapi, uvicorn, anthropic, pymupdf, keyring, platformdirs, pydantic and dev dependencies pytest, pytest-asyncio, playwright; run `uv sync` to produce `uv.lock`
- [X] T002 [P] Create `.gitignore` excluding `.venv/`, `*.db`, `*.db-wal`, `*.db-shm`, `.env`, `*.pdf` except under `tests/fixtures/`, `__pycache__/`, and the generated fixture-PDF output folder
- [X] T003 [P] Create the package skeleton with empty modules per plan.md: `src/philreader/{__init__,__main__}.py` and the subpackages `db/`, `db/repo/`, `ingest/`, `segment/`, `render/`, `glossary/`, `evaluation/`, `server/`, plus `src/philreader/static/{css,fonts,js}/`
- [X] T004 [P] Configure pytest in `pyproject.toml` (`[tool.pytest.ini_options]`: `asyncio_mode = "auto"`, testpaths `tests`, markers `ui` and `live`) and create `tests/__init__.py`, `tests/fixtures/__init__.py`, `tests/{unit,integration,ui}/__init__.py` and `tests/fixtures/{texts,recordings}/` (the package files let `uv run python -m tests.fixtures.<module>` work)
- [X] T005 [P] Vendor Source Serif 4 and Source Sans 3 WOFF2 files plus their OFL license text into `src/philreader/static/fonts/` (no CDN, Principle VI)
- [X] T006 [P] Create `profiles/philosophy/profile.toml` exactly as specified in [contracts/profile-format.md](contracts/profile-format.md) (id, version 1.0.0, reader_baseline, model, chunking, context, presets) and `profiles/pricing.toml` with Opus/Sonnet/Haiku prices per research R12
- [X] T007 [P] Create `profiles/philosophy/abbreviations.txt` (cf., i.e., e.g., viz., p., pp., vol., ch., ed., trans., Mr., St., and the rest of research R5's list) and `profiles/philosophy/hedge_cues.txt` (perhaps, in a certain sense, not only, may, might, seems, as it were, …)
- [X] T008 [P] Add public-domain Gutenberg source excerpts (Kant/Meiklejohn, Hegel/Baillie, Nietzsche/Zimmern) as UTF-8 files in `tests/fixtures/texts/` with a `SOURCES.md` listing each Gutenberg URL and edition (Principle VI fixture provenance)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Storage, security, configuration, profile loading, model-client plumbing, segmentation, and the app shell that every story needs

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

### Tests first (must fail before implementation)

- [X] T009 Write `tests/conftest.py`: an autouse socket guard that blocks every non-loopback connection; a `data_dir` fixture that points the app at a temp folder whose path contains spaces, non-ASCII characters (`Phänomenologie des Geistes`), and exceeds 260 characters; an `app_client` fixture (FastAPI TestClient with a known session token and `FakeModelClient`)
- [X] T010 [P] Write `tests/unit/test_config_paths.py`: data-dir resolution via platformdirs, long-path helper adds `\\?\` above 240 characters, files can be written and read under the T009 long non-ASCII path
- [X] T011 [P] Write `tests/unit/test_secrets_redaction.py`: the log filter replaces `sk-ant-[\w-]+` with `[redacted]`; a scan of every file in `tests/fixtures/recordings/` finds no secret pattern
- [X] T012 [P] Write `tests/unit/test_db_immutability.py`: migrations apply cleanly with WAL and foreign keys on; repository modules expose no UPDATE path for immutable/append-only tables (Document except `title`, ExtractionRecord, Page, Block, SourceSentence, Locator, RenderedSentence, Alignment, TermOccurrence, and all append-only tables); `Chunk.shown_version_id`, `Chunk.status`, and `Chunk.failure_reason` are the only mutable chunk columns
- [X] T013 [P] Write `tests/unit/test_sentences.py` covering research R5 rules and spec edge cases: no break after `cf.`, `i.e.`, `e.g.`, `p. 34`, `pp.`, single initials, `§ 9`; ellipses (`...`, `…`); closing quotes/brackets after terminal punctuation; no break inside parentheses/brackets; foreign phrases; spans are contiguous, non-overlapping and cover the text except inter-sentence whitespace (invariant of `data-model.md` `SourceSentence.start`/`SourceSentence.end`)
- [X] T014 [P] Write `tests/unit/test_chunking.py`: paragraph ≤ 250 words → one chunk; > 250 words → greedy groups of 2–4 sentences targeting 90–180 words; a trailing single-sentence group merges backward; `part_of_split` set on every chunk of a split block; chunks cover all sentences in order with no gaps or overlaps (`data-model.md` `Chunk.first_sentence_seq`, `Chunk.last_sentence_seq`, `Chunk.part_of_split`); short-chunk batching groups up to 5 neighbors under 40 words totalling < 300 words without merging chunks
- [X] T015 [P] Write `tests/unit/test_cache_hash.py`: `request_hash` is sha256 of canonical JSON (sorted keys, no whitespace, NFC strings) over `{model_resolved, prompt_id, prompt_version, profile_id, profile_version, params, system, messages}`; identical inputs → identical hash; any changed field (including `variant`, model id) → different hash; a cache hit returns the stored response and logs a zero-cost `cache_hit` row (`data-model.md` `ModelCall.request_hash`, `ModelCall.status`)
- [X] T016 [P] Write `tests/integration/test_api_security.py` per [contracts/http-api.md](contracts/http-api.md) transport rules: wrong Host → 421; foreign Origin → 403; state-changing request without allowed Origin or `Sec-Fetch-Site: same-origin` → 403; `/api/*` without `X-PR-Token` → 401; `GET /` and `/static/*` need no token; no `Access-Control-Allow-*` header ever; CSP, `nosniff`, `no-referrer` on every response and `Cache-Control: no-store` on `/api/*`; error body shape `{"error": {code, message, retryable}}`; startup refuses a non-loopback bind
- [X] T017 [P] Write `tests/unit/test_profiles.py`: loads `profiles/philosophy/profile.toml` and prompt front matter (`id`, `version`, `output_schema`); placeholder filling is deterministic and the filled system prompt is byte-identical across calls; a hint is wrapped in a delimited "style only" block
- [X] T018 [P] Write `tests/unit/test_model_resolution.py` (research R8a): picks the newest id matching `^claude-<family>-\d+(-\d+)*$` by `created_at`, skips dated snapshots; `pin` bypasses resolution; lookup failure keeps the last stored `resolved_model`; a 400 `invalid_request_error` triggers one retry on the previous model and marks the new one incompatible

### Implementation

- [X] T019 Implement `src/philreader/config.py`: data dir via platformdirs (`%LOCALAPPDATA%\PhilosophyReader`), `app.db`, `originals\`, `pages\` paths, long-path helper (`\\?\` prefix over 240 chars), port default 8765, loopback-only bind check (makes T010 pass)
- [X] T020 [P] Implement `src/philreader/secrets.py`: keyring get/set/delete (service `PhilosophyReader`, user `anthropic`), never reads env vars or files; logging redaction filter installed on the root logger (makes T011 pass)
- [X] T021 Write `src/philreader/db/migrations/0001_init.sql` creating every table in [data-model.md](data-model.md) with keys, foreign keys, CHECK constraints and indexes for: `data-model.md` `Document.kind`, `Document.original_sha256` (UNIQUE), `Document.page_numbering`, `Page.file_index`, `BoundarySet.source`, `BoundarySet.status`, `ReadingUnit.parent_id`, `Document.title`, `Document.original_path`, `Document.profile_id` (default `philosophy`), `Block.kind`, `SourceSentence.start`, `SourceSentence.end`, `SourceSentence.label`, `Locator.scheme`, `Locator.page_id`, `Chunk.first_sentence_seq`, `Chunk.last_sentence_seq`, `Chunk.shown_version_id`, `Chunk.status`, `PrereadVersion.status`, `RenderingVersion.author`, `RenderingVersion.seq`, `RenderedSentence.author`, `Alignment` composite PK, `GlossaryEntry.key` (UNIQUE with `document_id`), `GlossaryEntryVersion.origin`, `GlossaryEntryVersion.state`, `ModelCall.request_hash` (index), `ModelCall.purpose`, `ModelCall.status`, `RenderJob.status`, `SelfCheck.before`, `SelfCheck.after`, `SelfCheck.rendering_version_id`, and the `Setting` key/value table. Foreign keys are declared for every FK column in data-model.md, including `data-model.md` `ExtractionRecord.document_id`, `Page.document_id`, `BoundarySet.document_id`, `ReadingUnit.document_id`, `ReadingUnit.boundary_set_id`, `Block.reading_unit_id`, `SourceSentence.block_id`, `Locator.block_id`, `Chunk.block_id`, `PrereadVersion.reading_unit_id`, `RenderingVersion.chunk_id`, `RenderingVersion.based_on_version_id`, `RenderingVersion.preread_version_id`, `RenderedSentence.rendering_version_id`, `Alignment.rendered_sentence_id`, `Alignment.source_sentence_id`, `GlossaryEntry.document_id`, `GlossaryEntryVersion.entry_id`, `TermOccurrence.rendering_version_id`, `TermOccurrence.entry_id`, `TermOccurrence.entry_version_id`, `TermOccurrence.rendered_sentence_id`, `TermOccurrence.source_sentence_id`, `BackgroundNote.chunk_id`, `BackgroundNote.entry_id`, `RenderJob.reading_unit_id`, and `SelfCheck.chunk_id`
- [X] T022 Implement `src/philreader/db/connection.py`: sqlite3 connection with WAL, `foreign_keys=ON`, numbered migrations runner, ULID id generator, ISO-8601 UTC timestamp helper, sha256-of-NFC helper (per data-model.md Conventions)
- [X] T023 Implement repository modules in `src/philreader/db/repo/` (`documents.py`, `units.py`, `chunks.py`, `renderings.py`, `glossary.py`, `calls.py`, `settings.py`) with INSERT/SELECT only for immutable and append-only tables (including `data-model.md` `Block.text`, never modified after extraction); the only UPDATE statements allowed are `data-model.md` `Document.title`, `Chunk.shown_version_id`, `Chunk.status`/`Chunk.failure_reason`, `RenderJob.status`, and `Setting` values (makes T012 pass)
- [X] T024 [P] Implement `src/philreader/segment/sentences.py`: rule-based segmenter returning code-point spans into the immutable block text, loading abbreviations from the profile's `abbreviations.txt` (makes T013 pass)
- [X] T025 Implement `src/philreader/segment/chunking.py`: deterministic chunker and short-chunk batch planner driven by the profile's `[chunking]` table, setting `data-model.md` `Chunk.part_of_split` on every chunk of a split block (makes T014 pass; depends on T024)
- [X] T026 [P] Implement `src/philreader/render/profiles.py`: load `profile.toml`, prompt files and their front-matter versions, presets, deterministic placeholder filling, delimited hint block (makes T017 pass)
- [X] T027 [P] Implement `src/philreader/render/cache.py`: canonical JSON, `request_hash`, lookup of `ModelCall` rows with `status = ok`, zero-cost `cache_hit` logging (makes T015 pass)
- [X] T028 Implement `src/philreader/render/client.py`: `ModelClient` protocol (streaming structured-output call returning text deltas, final JSON, usage, `stop_reason`, served model); `AnthropicClient` using `AsyncAnthropic` with `output_config.format`, `output_config.effort`, adaptive thinking, the `server-side-fallback-2026-07-01` beta with the profile's `fallbacks`, SDK retries = 2, and mapping of `refusal`/`max_tokens`/400/401 to plain-language errors (research R8); `FakeModelClient` replaying JSON recordings from `tests/fixtures/recordings/` keyed by `request_hash`
- [X] T029 Implement the bare `tests/fixtures/rehash.py` (runnable as `uv run python -m tests.fixtures.rehash`) with a scenario registry that later tasks extend (T051 adds pre-read and chunk scenarios, T072 adds glossary-bearing scenarios): each synthetic recording stores its scenario inputs (fixture text, unit/chunk labels, preset/hint/variant) beside its response; the helper rebuilds each request with the current request builders and profile, recomputes `request_hash`, and rewrites the recording keys, so a prompt edit never requires hand-computing hashes; add `tests/unit/test_recordings_fresh.py` that fails with "run tests.fixtures.rehash" when any stored key is stale
- [X] T030 Implement `src/philreader/render/models.py`: family → newest model resolution at startup and every 24 h, stored in settings with time and previous value, pin bypass, incompatible-model fallback (makes T018 pass; depends on T028)
- [X] T031 Implement call logging in `src/philreader/db/repo/calls.py` + `src/philreader/render/cost.py` (pricing lookup only at this stage): every call writes a ModelCall row with `data-model.md` `ModelCall.purpose`, `ModelCall.model_family`, `ModelCall.model_resolved`, `ModelCall.model_served`, `ModelCall.input_hashes`, `ModelCall.prompt_id`, `ModelCall.prompt_version`, `ModelCall.profile_id`, `ModelCall.profile_version`, `ModelCall.params`, `ModelCall.response`, `ModelCall.stop_reason`, `ModelCall.usage`, `ModelCall.est_cost_usd`, `ModelCall.status`, and a scrubbed `ModelCall.error`
- [X] T032 Implement `src/philreader/server/security.py`: one ASGI middleware for Host allow-list (421), Origin check (403), state-change Origin/`Sec-Fetch-Site` rule (403), `X-PR-Token` on `/api/*` (401), security headers and CSP from research R6, no CORS; standard JSON error shape helper (makes T016 pass)
- [X] T033 Implement `src/philreader/server/app.py`: FastAPI app factory, static mount at `/static`, `GET /` serving `index.html`, session token (32 random bytes) generated at startup, DB migration and model resolution on startup, dependency injection of `ModelClient` (Anthropic or Fake)
- [X] T034 [P] Implement `src/philreader/server/routes_settings.py`: `GET/PATCH /api/settings` (font size 14–28, theme, overlay toggles, view mode, focus mode, self-check flag, last position), `GET /api/health` (key_configured, online, model info; never the key), `GET /api/calls?limit=`
- [X] T035 Implement `src/philreader/cli.py` and `src/philreader/__main__.py` per [contracts/cli.md](contracts/cli.md): `serve` (default; `--port`, `--no-browser`; prints and opens `http://127.0.0.1:<port>/#t=<token>`), `set-key` (getpass), `clear-key`, `paths`; exit codes 0/1/2/3; stub `eval`, `eval seed`, `record` that exit 1 with "not implemented yet"
- [X] T036 [P] Create the UI shell `src/philreader/static/index.html` (CSP-compatible, no inline scripts/styles, vendored fonts) and `src/philreader/static/js/api.js`: moves `#t=` fragment token into `sessionStorage`, clears the fragment, sends `X-PR-Token` on every fetch, parses the error shape, exposes an ndjson stream reader over `fetch()`; `src/philreader/static/js/main.js` hash router for library / import / boundaries / reader / settings views
- [X] T037 [P] Create `src/philreader/static/css/themes.css` (light and dark color tokens chosen for ≥ 4.5:1 contrast) and `src/philreader/static/css/reader.css` base typography (Source Serif 4 body, line-height 1.55, 65–72 ch measure, font size from a CSS variable)
- [X] T038 [P] Create `tests/ui/conftest.py`: starts the app on a free loopback port with `FakeModelClient` and the T009 data dir in a background thread, launches Playwright Chromium, opens the tokenized URL; helper to seed a document and rendered unit from fixtures

**Checkpoint**: Foundation ready — `uv run pytest` passes offline; `uv run philreader` opens an empty, token-protected app shell

---

## Phase 3: User Story 1 — Read a chapter side by side with a plain-English rendering (Priority: P1) 🎯 MVP

**Goal**: Paste a chapter, confirm a cost estimate, run the two-pass render (pre-read + per-chunk), and read it in paired, top-aligned rows with role notes and sentence hover highlighting.

**Independent Test**: Import a public-domain chapter as pasted text, render it with `FakeModelClient` recordings, and verify every source paragraph has a top-aligned rendering on the same row, every row has a role note, the rendering column is labeled AI-generated, and hovering any sentence highlights its counterpart(s) in < 100 ms.

### Tests for User Story 1 (write first, must fail) ⚠️

- [X] T039 [P] [US1] Write `tests/unit/test_alignment_validator.py` for research R10 rules 1–4: empty text or empty `covers` rejected; a `covers` id from another chunk rejected (FR-014); an uncovered source sentence rejected; duplicate rendered ids rejected; reordering and many-to-many within the chunk accepted; rendering text equals space-joined sentences (`data-model.md` `RenderingVersion.text`, `Alignment.source_sentence_id`)
- [X] T040 [P] [US1] Write `tests/unit/test_text_import.py`: pasted text splits into paragraph blocks on blank lines, block text is stored exactly as given (NFC), `data-model.md` `Document.kind` = `text`, `Document.page_numbering` = `none`, `BoundarySet.source` = `paste` with `BoundarySet.status` = `confirmed`; optional `boundaries` (block indices) yield several reading units; re-importing identical text returns the existing document (`Document.original_sha256`)
- [X] T041 [P] [US1] Write `tests/unit/test_prompt_building.py`: pre-read request contains the chapter text with `[p12]`/`[s12.3]` ids; chunk request has system = filled render prompt, user block A = chapter text + outline with a `cache_control` breakpoint, user block B = two preceding blocks' source text + target chunk(s) with sentence and chunk labels (research R9); batched short chunks go in one request
- [X] T042 [P] [US1] Write `tests/unit/test_cost_estimate.py` (research R12): chars ÷ ratio tokens, one cache write + cache reads, output ≈ 1.3 × source + thinking allowance, ±30 % range, cached chunks counted at zero; `estimate_id` expires after 10 minutes
- [X] T043 [P] [US1] Create hand-authored synthetic recordings in `tests/fixtures/recordings/us1_*.json` (pre-read and chunk outputs conforming to `contracts/preread-output.schema.json` and `contracts/rendering-output.schema.json`, including one reordered many-to-many chunk and one invalid-then-repaired chunk) for a Kant excerpt from `tests/fixtures/texts/`
- [X] T044 [P] [US1] Write `tests/integration/test_render_pipeline.py`: paste → estimate → render (FakeModelClient) → `GET /api/units/{id}`; asserts estimate required for multi-chunk render (`409 estimate_required`/`estimate_expired`), first chunk runs alone before fan-out, role notes stored per block, an invalid output triggers one `render_repair` call and a second failure sets `failed` with a plain reason and stores no RenderingVersion, rendering a second time with unchanged inputs makes no new paid call (SC-008), and the stream emits the event types in contracts/http-api.md
- [X] T045 [P] [US1] Write `tests/integration/test_resume.py`: kill a job mid-render, restart the app; `pending`/`streaming` chunks reset to `pending`, `POST …/render/resume` re-requests only non-`ready` chunks, completed chunks cost nothing
- [X] T046 [P] [US1] Write `tests/ui/test_rows_alignment.py`: for every row the source and rendering cells' bounding-box tops are equal and the next row starts level on both sides while scrolling (SC-001); only one scroll container; column header reads "Plain-English rendering — AI-generated"; each row shows a role note
- [X] T047 [P] [US1] Write `tests/ui/test_hover.py`: hovering a rendered sentence highlights the covered source sentence(s); hovering a source sentence highlights every covering rendered sentence (including reordered ones); measured highlight latency < 100 ms (SC-002); streaming partial text has no hover links

### Implementation for User Story 1

- [X] T048 [US1] Implement `src/philreader/ingest/text_import.py`: pasted text → Document (`data-model.md` `Document.profile_id` set to the chosen profile), ExtractionRecord (`data-model.md` `ExtractionRecord.raw_text`, `ExtractionRecord.extractor_version`), BoundarySet, ReadingUnit(s), Blocks, SourceSentences (T024), Chunks (T025), with `data-model.md` `ReadingUnit.text_sha256`, `Block.text_sha256`, `Block.word_count`, `Chunk.text_sha256` computed per Conventions (makes T040 pass)
- [X] T049 [P] [US1] Write prompts `profiles/philosophy/prompts/preread.md` and `profiles/philosophy/prompts/render.md` with front matter; `render.md` states the FR-009 fidelity rules, the FR-010 baseline reader, the FR-011 term rule, and the FR-014 alignment rules, per [contracts/profile-format.md](contracts/profile-format.md); add `profiles/philosophy/prompts/render_repair.md` that appends the validator's error list. These prompts are version 1.0.0 drafts: under Principle X they are not considered merged until the first evaluation results are committed (evaluation phase, T087)
- [X] T050 [US1] Implement `src/philreader/render/alignment.py` `validate_rendering(chunk, glossary, output)` for rules 1–4 returning resolved sentences and alignments or a list of plain-language errors, enforcing `data-model.md` `Alignment.source_sentence_id` (same chunk only) (makes T039 pass)
- [X] T051 [US1] Implement `src/philreader/render/prompts.py`: deterministic request builders for pre-read and chunk rendering with cache breakpoint and batching; register pre-read and chunk scenarios in `tests/fixtures/rehash.py` and rehash the T043 recordings (makes T041 pass)
- [X] T052 [US1] Implement `src/philreader/render/cost.py` estimate function and estimate storage with `estimate_id` and expiry; ratio refinement from logged usage stored in settings (makes T042 pass)
- [X] T053 [US1] Implement `src/philreader/render/preread.py`: streamed pre-read with incremental JSON parsing that hands off outline (and glossary) before role notes finish; writes PrereadVersion (`data-model.md` `PrereadVersion.outline`, `PrereadVersion.glossary_candidates` stored raw, `PrereadVersion.status`, `PrereadVersion.role_notes`, `PrereadVersion.background_flags`, `PrereadVersion.provenance_call_id`); emits `preread` and `role_note` events
- [X] T054 [US1] Implement `src/philreader/render/chunk_render.py` initial path: build request (T051), cache lookup (T027), stream call (`ModelCall.purpose` = `render`), emit `chunk_partial`, validate (T050), one repair attempt (`ModelCall.purpose` = `render_repair`), then insert RenderingVersion + RenderedSentences + Alignments in one transaction (`data-model.md` `RenderingVersion.text` as the single-space join of the rendered sentences, `RenderingVersion.seq`, `RenderingVersion.author` = `ai`, `RenderingVersion.request` kind `initial`, `RenderingVersion.validated_at`, `RenderingVersion.preread_version_id`, `RenderingVersion.provenance_call_id`) and set `Chunk.shown_version_id`; on final failure set `Chunk.status` = `failed` with `Chunk.failure_reason`
- [X] T055 [US1] Implement `src/philreader/render/jobs.py`: in-process asyncio queue per reading unit, concurrency 4, first chunk alone until its first token then fan-out, chunk state machine from data-model.md (`Chunk.status`), RenderJob rows (`data-model.md` `RenderJob.confirmed_at`, `RenderJob.status`), job progress events with `spent_usd`, startup reset of `pending`/`streaming` → `pending` and resume (makes T044, T045 pass)
- [X] T056 [US1] Implement `src/philreader/server/routes_documents.py` text import and library endpoints: `POST /api/documents/text`, `GET /api/documents`, `GET /api/documents/{id}`
- [X] T057 [US1] Implement `src/philreader/server/routes_reading.py`: `GET /api/units/{id}` returning the full row payload of contracts/http-api.md (chunk-relative source text and offsets translated from block offsets, role note, split index/count, status, shown version with sentences and `covers`), and `GET /api/units/{id}/stream` as `application/x-ndjson`
- [X] T058 [US1] Implement `src/philreader/server/routes_rendering.py`: `POST /api/units/{id}/render/estimate`, `POST /api/units/{id}/render` (requires fresh `estimate_id` for > 1 chunk; `409 boundaries_unconfirmed` when no confirmed BoundarySet), `POST /api/units/{id}/render/resume`
- [X] T059 [P] [US1] Implement `src/philreader/static/js/library.js` (document list with rendered/total units) and `src/philreader/static/js/import.js` paste-text form (title + text)
- [X] T060 [US1] Implement `src/philreader/static/js/reader.js`: one CSS grid per unit (margin | source | rendering), one row per chunk, all text via `textContent`, column header label, role note line above the rendering cell, split-paragraph bracket and "¶ continues" cue, status chips, streaming partial text in the "not yet checked" style, estimate/confirm dialog and Render button, stream consumption that swaps in `chunk_ready` versions; role-note overlay toggle `4` registered in `keyboard.js` and persisted via `PATCH /api/settings` (FR-028)
- [X] T061 [US1] Implement `src/philreader/static/js/alignment-hover.js`: build `source → rendered[]` and inverse maps on load from `covers`; hover toggles a class on precomputed element lists (no DOM search on hover); hover-highlight overlay toggle `2` registered in `keyboard.js` and persisted via `PATCH /api/settings` (FR-028) (makes T047 pass)
- [X] T062 [US1] Implement `src/philreader/static/js/keyboard.js` base keymap: `j`/`k` current-row focus ring and scroll, `+`/`-`/`0` font size 14–28 px persisted via `PATCH /api/settings`, `Esc` closes panel/dialog, `?` keyboard help overlay; single-letter keys ignored in text inputs; registration API for keys added by later stories
- [X] T063 [US1] Style the grid, rows, role notes, status chips, hover highlight, and current-row focus ring in `src/philreader/static/css/reader.css` (makes T046 pass)

**Checkpoint**: User Story 1 is fully functional — pasted chapter renders and reads side by side (MVP)

---

## Phase 4: User Story 2 — Consistent, traceable terminology through a glossary (Priority: P1)

**Goal**: Pre-read glossary candidates merge into a per-document glossary under user-wins precedence; relevant entries go into every chunk request; term occurrences are validated, underlined, and trace to the exact source string; the reader can edit, add, and remove entries.

**Independent Test**: Render a chapter with a term used ≥ 5 times; every occurrence uses the glossary form, is underlined, and highlights its exact source string when clicked; edit the gloss and regenerate a later row — the edited form appears and is never overwritten.

### Tests for User Story 2 (write first, must fail) ⚠️

- [X] T064 [P] [US2] Write `tests/unit/test_glossary_precedence.py` covering precedence rules 1–4 of data-model.md: pre-read merge adds a version only when the current version has `data-model.md` `GlossaryEntryVersion.origin` = `ai` or the entry is new; a user version or user `removed` tombstone (`GlossaryEntryVersion.state`) blocks it and the candidate stays only in `PrereadVersion.glossary_candidates`; only `active` versions are supplied to rendering; `GlossaryEntry.key` is the NFC-casefolded term and duplicates map to one entry
- [X] T065 [P] [US2] Write `tests/unit/test_terms.py`: surface-form matching selects entries whose forms occur in the chunk or the two preceding blocks; validator rule 5 resolves `rendered` and `source` strings to offsets, rejects an unknown entry, a `rendered` string absent from the rendered sentence, a `source` string not matching code-point-exactly, and a source sentence not aligned to the rendered sentence (`data-model.md` `TermOccurrence.source_sentence_id`, `TermOccurrence.s_start`, `TermOccurrence.s_end`, `TermOccurrence.r_start`, `TermOccurrence.r_end`); rule 6 rejects a rendering missing a user-edited entry's `GlossaryEntryVersion.rendered_as` when its surface form occurs in the chunk
- [X] T066 [P] [US2] Create synthetic recordings `tests/fixtures/recordings/us2_*.json` with glossary candidates and term occurrences for a term repeated ≥ 5 times, plus a post-edit regeneration
- [X] T067 [P] [US2] Write `tests/integration/test_glossary_api.py`: list/get/create/patch/delete endpoints; PATCH creates a new `user` version; DELETE writes a tombstone and deletes nothing; a later pre-read does not override the user version; regeneration after an edit sends the edited entry and the stored rendering uses its `rendered_as`; `glossary_changed` stream event emitted
- [X] T068 [P] [US2] Write `tests/ui/test_terms_panel.py`: terms carry a dotted underline (no fill); clicking opens the side panel with term, gloss, origin badge, occurrences with pages; the exact source string is highlighted and scrolled into view; toggle `1` hides underlines while the panel stays reachable; `g` opens/cycles terms of the current row

### Implementation for User Story 2

- [X] T069 [US2] Implement `src/philreader/glossary/service.py`: key normalization, precedence-safe merge of pre-read candidates, user create/edit/remove as new versions (`data-model.md` `GlossaryEntryVersion.seq`, `GlossaryEntryVersion.surface_forms`, `GlossaryEntryVersion.source_call_id`), active-entry lookup; candidates blocked by precedence rules 2–3 remain only in `data-model.md` `PrereadVersion.glossary_candidates` (makes T064 pass)
- [X] T070 [US2] Implement `src/philreader/render/terms.py`: relevant-entry selection by surface forms and source-offset resolution of term occurrences (makes the matching half of T065 pass)
- [X] T071 [US2] Extend `src/philreader/render/alignment.py` with validator rules 5 and 6 using `terms.py`: resolve `data-model.md` `TermOccurrence.r_start`, `TermOccurrence.r_end`, `TermOccurrence.s_start`, `TermOccurrence.s_end`, require `TermOccurrence.source_sentence_id` to be aligned to the rendered sentence, and require a user-edited entry's `data-model.md` `GlossaryEntryVersion.rendered_as` when its surface form occurs in the chunk (makes T065 pass)
- [X] T072 [US2] Extend `src/philreader/render/prompts.py`: pre-read user content lists existing user-edited entries; chunk user block B (after the cache breakpoint) lists relevant active entries with `g<n>` labels; extend `src/philreader/render/preread.py` to call the glossary merge as soon as the glossary section streams in; register glossary-bearing scenarios in `tests/fixtures/rehash.py` and rehash the T043 and T066 recordings
- [X] T073 [US2] Extend `src/philreader/render/chunk_render.py` to insert TermOccurrence rows with the validator-resolved offsets (`data-model.md` `TermOccurrence.r_start`, `TermOccurrence.r_end`, `TermOccurrence.s_start`, `TermOccurrence.s_end`) and `data-model.md` `TermOccurrence.entry_version_id` set to the version supplied in the request, and record supplied entry versions in `ModelCall.input_hashes`
- [X] T074 [US2] Implement `src/philreader/server/routes_glossary.py` per contracts/http-api.md (list with occurrence counts; entry with versions and occurrences joined to each chunk's shown version plus a surface-form scan of source sentences; create; patch; delete-as-tombstone) and emit `glossary_changed`; add `terms` to the `shown_version` payload in `routes_reading.py`
- [X] T075 [US2] Implement `src/philreader/static/js/panel.js`: right-hand side panel with glossary entry view (origin badge "AI-suggested" / "Edited by you", occurrences, edit form), source-string highlight and scroll-into-view, `Esc` close
- [X] T076 [US2] Render term underlines in `src/philreader/static/js/reader.js` from term offsets (Text nodes + span wrappers, no `innerHTML`), wire click → panel, register `g` and overlay toggle `1` in `keyboard.js`, persist toggle in settings, style dotted underline in `reader.css` (makes T068 pass)

**Checkpoint**: User Stories 1 and 2 work independently; glossary is consistent and traceable

---

## Phase 5: Evaluation Harness (Principles I and X; SC-003)

**Purpose**: The live evaluation set, two-judge grading, and seeded-flaw judge gates required before any prompt or profile change is accepted. Deterministic parts are test-first (Principle XI).

- [X] T077 [P] Write `tests/unit/test_eval_signals.py`: hedge/negation cues present in a source sentence but absent from every aligned rendered sentence are reported; glossary retention and alignment validity signals; cue hit + both judges pass → flagged
- [X] T078 [P] Write `tests/unit/test_eval_seed.py`: applying a typed edit `{type, rendered_sentence, original_span, replacement}` changes exactly one span; deterministic checks accept a real dropped hedge/negation/added example/term replacement and reject edits that don't match their type
- [X] T079 [P] Write `tests/unit/test_eval_judges.py`: verdict merge (clean only if both judges pass every criterion; disagreement → not clean + flagged); per-judge catch rate overall and per flaw type; gate thresholds ≥ 90 % / ≥ 80 %; pair catch rate; runner refuses a judge family equal to the renderer family; clean shares computed separately for initial, sentence-regenerated, and repaired renderings, with exit code 5 when any of them is < 95 % clean; exit code 4 when judge-invalid
- [X] T080 [P] Create `eval/config.toml` (judges `["sonnet", "haiku"]`, gates, passage selection, sentence-regeneration sample size), `eval/rubric.md` (versioned; six pass/fail criteria with required quoted spans), `eval/repair/*.json` (about 10 invalid chunk outputs, one per validator rule, each with its passage id), and `eval/seeded/.gitkeep`, `eval/results/.gitkeep`
- [X] T081 [P] Assemble ~120 public-domain passages with surrounding chapter text in `eval/passages/*.json` (Kant/Meiklejohn, Hegel/Baillie, Nietzsche/Zimmern, Schopenhauer/Haldane–Kemp, Spinoza/Elwes, Fichte/Kroeger), including heavy hedging, nested negations, long paragraphs, dense coined terms; record sources in `eval/passages/SOURCES.md`
- [X] T082 Implement `src/philreader/evaluation/signals.py` (makes T077 pass)
- [X] T083 Implement `src/philreader/evaluation/seed.py`: seeded-flaw generation via structured output (purpose `eval_seed`), local application, deterministic type checks, writes to `eval/seeded/` (makes T078 pass)
- [X] T084 Implement `src/philreader/evaluation/judges.py`: rubric prompt building, judge calls (purpose `eval_judge`), verdict merge, catch rates, gates (makes T079 pass)
- [X] T085 Implement `src/philreader/evaluation/runner.py`: render passages with the two-pass pipeline (purpose `eval_render`); for each sampled passage also regenerate one rendered sentence through the `render_sentence` prompt and grade the resulting version, so sentence-regeneration fidelity is measured; drive the `render_repair` prompt with a fixed set of deliberately invalid first outputs stored in `eval/repair/` and grade the repaired renderings; report clean shares for initial, sentence, and repaired renderings separately (each must be ≥ 95 %); grade with both judges, grade the seeded set, apply gates, estimate + confirm (`--yes`), `--limit`, `--timing` (time to first streamed row, SC-010), write `eval/results/<date>-<profile>-<version>.{json,md}` with versions, resolved models, scores, gates, flagged passages, cost, comparison with the previous results file
- [X] T086 Wire `eval`, `eval seed`, and `record <scenario>` into `src/philreader/cli.py` per contracts/cli.md (live commands exit 2 without a key; `record` scrubs credentials and refuses to write a recording matching a secret pattern)
- [ ] T087 **DEFERRED by the owner (2026-12-13). Do not run it or treat it as blocking.** It will be covered by the single full evaluation run after feature 003 (see 002 T057). Run `uv run philreader eval seed` then `uv run philreader eval --profile philosophy`; commit the first `eval/results/` files together with the prompts and profile from T049, then merge branch `001-side-by-side-reader` to `main` (the first point at which prompts reach `main`). If a judge gate fails, fix `eval/rubric.md` or the judge prompt and re-run on the same seeded set; if the clean share is below 95 %, revise the prompts (bumping versions) and re-run, repeating until both pass (Principle XI). Escalate to the owner only for decisions the profile can't make alone, such as changing model family or accepting a higher cost

---

## Phase 6: User Story 3 — Import a PDF and confirm chapter boundaries (Priority: P1)

**Goal**: Import a PDF with a text layer, clean it deterministically, propose reading-unit boundaries from bookmarks or heading cues, and let the reader confirm/move/add/remove boundaries on page thumbnails before any rendering.

**Independent Test**: Import a fixture PDF with bookmarks and one without; boundaries come from bookmarks in the first and from heading cues (marked inferred) in the second; move, add, and remove a boundary on thumbnails and confirm — reading units match exactly; a scan-like PDF is rejected with the no-text message.

### Tests for User Story 3 (write first, must fail) ⚠️

- [X] T088 [US3] Implement `tests/fixtures/make_pdfs.py` (runnable as `python -m tests.fixtures.make_pdfs <out>`): generates from `tests/fixtures/texts/` PDFs with bookmarks, without bookmarks but with "Chapter n"/"§ n" headings in larger type, running headers/footers and page numbers, footnotes below a rule in smaller type, hyphenation across lines and across a page break, a paragraph continuing across a page, page labels that differ from file indices, a no-text-layer PDF, and file names with spaces and non-ASCII (`Phänomenologie des Geistes.pdf`)
- [X] T089 [P] [US3] Write `tests/unit/test_pdf_extract.py`: spans → lines → blocks; paragraph breaks on indent, gap > 1.4 × median, font-size change; cross-page paragraph join; footnotes become `note` blocks at the end of the unit and never merge into body text (`data-model.md` `Block.kind`, `Block.seq`); no-text-layer detection (< 20 chars on > 80 % of pages) raises before any Document row is committed
- [X] T090 [P] [US3] Write `tests/unit/test_cleanup.py` (research R3a): running elements in top/bottom 8 % repeating on ≥ 30 % of a 10-page window and lone page numbers are removed and recorded in `data-model.md` `ExtractionRecord.removed_elements`; hyphen joins only line-final `-` + lowercase, kept when the hyphenated form appears elsewhere, each decision logged in `ExtractionRecord.hyphenation_joins`; body words otherwise unchanged
- [X] T091 [P] [US3] Write `tests/unit/test_boundaries.py` (research R4): bookmark level selection (3–60 entries, median spacing ≥ 3 pages, shallowest); heading-cue scoring with the `§`, Chapter/Part/Book/Section and roman-numeral regexes, `inferred = true`; boundaries snap to block starts; confirming writes a new `user` BoundarySet and keeps the proposal (`data-model.md` `BoundarySet.source`, `BoundarySet.status`, `BoundarySet.boundaries`)
- [X] T092 [P] [US3] Write `tests/integration/test_pdf_import_api.py`: `POST /api/documents/pdf` → 201 with the original retained under `originals\<sha256>.pdf` (`data-model.md` `Document.original_path`, `Document.original_sha256`, `ExtractionRecord.extractor_version`); identical re-import opens the existing document; no-text PDF → `422 no_text_layer` and no rows; proposal endpoint; `PUT …/boundaries` creates reading units exactly as given; render before confirmation → `409 boundaries_unconfirmed`; thumbnail and per-page block-start endpoints
- [X] T093 [P] [US3] Write `tests/ui/test_boundaries_ui.py`: thumbnails show proposed boundaries; the reader moves one, adds one, removes one, confirms; inferred proposals show the "inferred" notice

### Implementation for User Story 3

- [X] T094 [US3] Implement `src/philreader/ingest/pdf_extract.py`: PyMuPDF `get_text("dict")` spans → lines → blocks with page index and per-line positions retained for locators, paragraph detection, cross-page joins, no-text-layer check, `EXTRACTOR_VERSION` + PyMuPDF version recorded in `data-model.md` `ExtractionRecord.extractor_version`; block text is final once emitted (`data-model.md` `Block.text`); body blocks numbered in source order per `data-model.md` `Block.seq` (makes T089 pass)
- [X] T095 [US3] Implement `src/philreader/ingest/cleanup.py`: running-element classification, footnote separation into `note` blocks placed after the unit's body blocks (`data-model.md` `Block.seq`, `Block.kind`), hyphenation joins with logged decisions, written to `data-model.md` `ExtractionRecord.removed_elements` and `ExtractionRecord.hyphenation_joins` (makes T090 pass)
- [X] T096 [US3] Implement `src/philreader/ingest/boundaries.py`: bookmark proposal, heading-cue proposal, snapping, confirmation into BoundarySet (`data-model.md` `BoundarySet.boundaries`, `BoundarySet.source`, `BoundarySet.status`) + ReadingUnits (hierarchy via `data-model.md` `ReadingUnit.parent_id`; v1 renders leaf units) and creation of Blocks/SourceSentences/Chunks per unit (makes T091 pass)
- [X] T097 [US3] Implement `src/philreader/ingest/pages.py`: Page rows (`data-model.md` `Page.file_index`, `Page.width`, `Page.height`) and on-demand cached PNGs under `pages\<doc>\<index>-<dpi>.png` via the long-path helper (thumbnails ~150 px; images at `dpi`)
- [X] T098 [US3] Add PDF endpoints to `src/philreader/server/routes_documents.py`: `POST /api/documents/pdf` (multipart; retain original at `data-model.md` `Document.original_path`; set `data-model.md` `Document.profile_id`; write Document, ExtractionRecord, Pages, proposed BoundarySet in one transaction), `GET …/boundaries/proposal`, `PUT …/boundaries`, `GET …/pages/{i}/thumbnail`, `GET …/pages/{i}/image`, `GET …/pages/{i}/blocks` (makes T092 pass)
- [X] T099 [US3] Add PDF upload to `src/philreader/static/js/import.js` with the no-text-layer message, and implement `src/philreader/static/js/boundaries.js`: thumbnail grid (images fetched with the token header, shown via `blob:` URLs), boundary markers snapped to block starts, move/add/remove/retitle, inferred notice, Confirm (makes T093 pass)

**Checkpoint**: PDFs import, boundaries are confirmed, and confirmed units render with the US1/US2 pipeline

---

## Phase 7: User Story 4 — Control each paragraph's rendering (Priority: P2)

**Goal**: Per-row menu with regenerate (presets, custom hint, fresh variant), single-sentence regenerate, version arrows, sentence-by-sentence edit, copy with AI note, and pending/streaming/failed status with retry. Every action appends a version.

**Independent Test**: On one row, regenerate with a preset and with a custom hint, step through versions, edit a sentence, copy the rendering, and confirm all earlier versions remain reachable.

### Tests for User Story 4 (write first, must fail) ⚠️

- [X] T100 [P] [US4] Write `tests/unit/test_regenerate_requests.py`: preset and hint enter the request (hint delimited, ≤ 500 chars) and the hash; a bare regenerate uses the next unused `variant`; repeating the same variant is a cache hit; sentence regenerate requests only one sentence and the result keeps every other sentence and alignment unchanged (`data-model.md` `RenderingVersion.request`, `RenderingVersion.based_on_version_id`); sentence calls are logged with `ModelCall.purpose` = `render_sentence`
- [X] T101 [P] [US4] Write `tests/unit/test_user_edit.py`: an edit creates a new version with `data-model.md` `RenderingVersion.author` = `user` and `RenderingVersion.provenance_call_id` NULL; the edited sentence gets `RenderedSentence.author` = `user` and others keep theirs; coverage is copied so alignment stays valid; term occurrences whose rendered string no longer occurs are dropped; an emptied sentence → 422
- [X] T102 [P] [US4] Create synthetic recordings `tests/fixtures/recordings/us4_*.json` for preset, hint, variant, sentence regeneration, and a refusal
- [X] T103 [P] [US4] Write `tests/integration/test_versions_api.py`: regenerate/sentence-regenerate/retry return 202 with single-chunk `est_usd` and no estimate required; versions list and get; `PUT …/shown-version`; `POST …/versions` user edit; copy-text appends the AI note (and "edited by reader" variant); while regenerating, the previous shown version stays visible until the new one is ready; refusal → `failed` with plain reason
- [X] T104 [P] [US4] Write `tests/ui/test_row_menu.py`: menu actions by mouse and by keys `r` (picker, `Enter`), `s`, `[`/`]` ("‹ 2/3 ›"), `e`, `c` (clipboard text contains the AI note); edited badge; failed chip shows reason and Retry

### Implementation for User Story 4

- [ ] T105 [P] [US4] **Prompt is written; only the eval run is left, DEFERRED by the owner (2026-12-13) with 002 T057. Not blocking.** Write `profiles/philosophy/prompts/render_sentence.md` (front matter; fidelity rules; one sentence with its covers, chunk context) and bump `profiles/philosophy/profile.toml` version; then run `uv run philreader eval --profile philosophy` and commit the new `eval/results/` files in the same change (Principle X; gates pass and ≥ 95 % clean)
- [X] T106 [US4] Extend `src/philreader/render/chunk_render.py` with regenerate (preset/hint/variant), sentence regenerate (new version copying untouched sentences, alignments and term occurrences), and retry; regenerate keeps `Chunk.shown_version_id` until the new version validates; sentence regenerations set `data-model.md` `RenderingVersion.based_on_version_id` and log `ModelCall.purpose` = `render_sentence` (makes T100 pass)
- [X] T107 [US4] Implement user edits in `src/philreader/render/chunk_render.py` (or a `render/edits.py` helper called from it): sentence-by-sentence edits into a new user version with copied coverage and `data-model.md` `RenderingVersion.based_on_version_id` set (makes T101 pass)
- [X] T108 [US4] Add chunk endpoints to `src/philreader/server/routes_rendering.py`: regenerate, sentence regenerate, retry, versions list/get, shown-version, user edit, copy-text (makes T103 pass)
- [X] T109 [US4] Implement the row menu in `src/philreader/static/js/reader.js`: preset/hint picker, version arrows, sentence-by-sentence editor, copy via Clipboard API, status chip with Retry and plain reason, edited badge; register `r`, `s`, `[`, `]`, `e`, `c` in `keyboard.js` (makes T104 pass)

**Checkpoint**: Paragraph-level control works without losing any version

---

## Phase 8: User Story 5 — Read first, then check (focus mode) (Priority: P2)

**Goal**: Focus mode hides every rendering behind a same-width "Reveal (Space)" placeholder; revealing shows one row and its role note; optional self-check records before/after answers.

**Independent Test**: Enable focus mode on a rendered chapter; all renderings are hidden; reveal one row by mouse and by `Space`; other rows stay hidden; turning focus off shows all.

### Tests for User Story 5 (write first, must fail) ⚠️

- [X] T110 [P] [US5] Write `tests/ui/test_focus_mode.py`: `f` toggles focus mode; source and row layout unchanged (row tops still equal); `Space` reveals only the current row and its role note; turning off shows all; with self-check on, `1`–`3` answer the prompt before and after reveal instead of toggling overlays, and `Space` skips without recording
- [X] T111 [P] [US5] Write `tests/integration/test_self_check_api.py`: `POST /api/chunks/{id}/self-check` stores `data-model.md` `SelfCheck.before`/`SelfCheck.after` against `SelfCheck.rendering_version_id`; `GET /api/self-check/summary` returns answered count and before/after yes shares

### Implementation for User Story 5

- [X] T112 [US5] Add self-check endpoints to `src/philreader/server/routes_settings.py`, storing answers against the revealed version (`data-model.md` `SelfCheck.rendering_version_id`, `SelfCheck.before`, `SelfCheck.after`) (makes T111 pass)
- [X] T113 [US5] Implement `src/philreader/static/js/focus.js`: focus state persisted in settings, per-row reveal set, placeholder cells, optional self-check prompt flow; register `f` and `Space` in `keyboard.js`; placeholder styles in `reader.css` (makes T110 pass)

**Checkpoint**: Focus mode works on any rendered chapter

---

## Phase 9: User Story 6 — Check the extraction against the original page (Priority: P2)

**Goal**: The margin shows printed page numbers (or a declared PDF-index fallback) at the exact offset where each page begins, with "view original page" opening the page image in the side panel.

**Independent Test**: Import the fixture PDF whose printed labels differ from file indices; the margin shows printed numbers, a cross-page paragraph shows the marker mid-paragraph, and "view original page" shows the matching image without moving the reading position.

### Tests for User Story 6 (write first, must fail) ⚠️

- [X] T114 [P] [US6] Write `tests/unit/test_pagelabels.py` (research R3b): PDF page labels used when defined (`data-model.md` `Document.page_numbering` = `labels`); otherwise inferred from removed running elements when an arabic/roman token rises by 1 per page with constant offset over ≥ 5 pages (`inferred`); otherwise `file_index` with an `ExtractionRecord.warnings` entry; `Page.printed_label` set accordingly
- [X] T115 [P] [US6] Write `tests/unit/test_locators.py`: one page Locator at offset 0 of each block's first page and one at the exact code-point offset where a cross-page paragraph changes page (`data-model.md` `Locator.offset`, `Locator.scheme` = `page`, `Locator.page_id`, `Locator.display` including the `[PDF p. 37]` fallback form); locators are translated to chunk-relative offsets in the unit payload
- [X] T116 [P] [US6] Write `tests/ui/test_pages.py`: margin shows "p. 134"-style markers; mid-paragraph marker for a page break; "view original page" (button and `p`) opens the image in the side panel and the scroll position is unchanged; fallback markers read "PDF p. N" and the unit header explains the fallback

### Implementation for User Story 6

- [X] T117 [US6] Implement `src/philreader/ingest/pagelabels.py` and call it from the PDF import path to set `data-model.md` `Page.printed_label`, `Document.page_numbering`, and the `page_numbering_fallback` entry in `ExtractionRecord.warnings` (makes T114 pass)
- [X] T118 [US6] Create Locator rows during unit creation in `src/philreader/ingest/boundaries.py` from the per-line page positions kept by `pdf_extract.py`, setting `data-model.md` `Locator.offset`, `Locator.scheme`, `Locator.page_id`, and `Locator.display` (printed label, or `[PDF p. N]` for the `file_index` fallback); include `locators` and `page_numbering` in `GET /api/units/{id}` in `routes_reading.py` (makes T115 pass)
- [X] T119 [US6] Render page markers in the margin and inline break markers in `src/philreader/static/js/reader.js`; add page-image view to `src/philreader/static/js/panel.js` (blob URL); register `p` in `keyboard.js`; fallback header notice (makes T116 pass)

**Checkpoint**: Page numbers and original-page checks work for PDF documents

---

## Phase 10: User Story 7 — Background and sentence view, kept out of the way (Priority: P3)

**Goal**: Flagged rows get an unobtrusive marker that opens an AI-generated background note in the side panel only; sentence view lines up sentences from stored alignment with no new rendering.

**Independent Test**: Open a background note from a flagged row and confirm it appears only in the side panel with its label; switch to sentence view and confirm no network request to the model is made.

### Tests for User Story 7 (write first, must fail) ⚠️

- [X] T120 [P] [US7] Create synthetic recording `tests/fixtures/recordings/us7_background.json` and write `tests/integration/test_background_api.py`: `POST /api/chunks/{id}/background` generates once (`data-model.md` `BackgroundNote.topic` from `PrereadVersion.background_flags`, `BackgroundNote.provenance_call_id`), then serves from storage; label "AI-generated background"; only flagged rows report `background.available`
- [X] T121 [P] [US7] Write `tests/ui/test_background_and_sentence_view.py`: "ⓘ" marker only on flagged rows; click or `b` opens the panel note, styled distinctly from renderings and never inline; toggle `3` hides markers; `v` switches to sentence view where each source sentence sits on a sub-row with its covering rendered sentences (a multi-source sentence appears once with a bracket), and no `/api` rendering request is issued

### Implementation for User Story 7

- [ ] T122 [P] [US7] **Prompt is written; only the eval run is left, DEFERRED by the owner (2026-12-13) with 002 T057. Not blocking.** Write `profiles/philosophy/prompts/background.md` (front matter; short context for the baseline reader; never restates or alters the rendering) and bump the profile version; then run `uv run philreader eval --profile philosophy` and commit the new `eval/results/` files in the same change (Principle X)
- [X] T123 [US7] Implement background generation (purpose `background`, cache lookup, BackgroundNote insert with `data-model.md` `BackgroundNote.chunk_id` (v1 attaches to chunks; `BackgroundNote.entry_id` stays NULL), `BackgroundNote.topic` from the pre-read flag, `BackgroundNote.provenance_call_id`) in `src/philreader/render/chunk_render.py` or a new `src/philreader/render/background.py`, and the endpoint in `src/philreader/server/routes_rendering.py`; add `background` to the row payload (makes T120 pass)
- [X] T124 [US7] Add background markers and panel view (`panel.js`), sentence view layout from stored alignment (`reader.js`, `reader.css`), register `b`, `v`, `3`, and `J`/`K` sentence stepping in `keyboard.js`; persist view mode in settings (makes T121 pass)

**Checkpoint**: All user stories are independently functional

---

## Phase 11: Polish & Cross-Cutting Concerns

**Purpose**: Improvements that affect multiple user stories

- [X] T125 [P] Implement offline handling: provider-unreachable detection in `src/philreader/render/client.py` and `503 {code: "offline"}` for render/regenerate/retry/background in the route modules; UI message "needs an internet connection"; add `tests/integration/test_offline.py` (rendered unit readable with the provider unreachable; SC-009)
- [X] T126 [P] Implement `src/philreader/static/js/settings.js`: theme, font size, overlay toggles (including `4` role notes), self-check switch and summary, call log table (`GET /api/calls`) with cache hits and served-vs-requested model, model-change notice suggesting `philreader eval` (research R8a)
- [X] T127 [P] Write `tests/ui/test_keyboard_and_contrast.py`: every action in the research R16 keymap works without a mouse (SC-006); `Tab` reaches row menu and side panel; overlay toggles `1`–`4` persist across reload; computed text/background contrast ≥ 4.5:1 in light and dark themes
- [X] T128 [P] Write `tests/unit/test_no_outbound.py`: static files reference no external URL; CSP `connect-src 'self'`; the only host the server code targets is `api.anthropic.com` (Principle VI)
- [X] T129 [P] Write `tests/ui/test_untrusted_content.py` and `tests/unit/test_no_innerhtml.py` (Principle XIV): pasted source text and a synthetic model rendering/gloss/background containing `<script>`, `<img src=x onerror=…>`, and `javascript:` links display as literal text, execute nothing, and add no elements; a static scan of `src/philreader/static/js/` finds no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, or `document.write` used with data
- [X] T130 Write `tests/integration/test_end_to_end.py` covering quickstart.md sections 2–4 with FakeModelClient (paste → render → glossary edit → regenerate → focus; PDF → boundaries → pages; re-render is all cache hits; resume after restart)
- [X] T131 [P] Write `README.md` at the repository root: what the app is, setup commands from quickstart.md, data locations, the profile change procedure, and the PyMuPDF AGPL note
- [ ] T132 Run the full offline suite `uv run pytest` and walk through [quickstart.md](quickstart.md) sections 1–6 by hand, including the security spot checks and `netstat` loopback check

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup**: no dependencies
- **Foundational**: depends on Setup; BLOCKS all user stories
- **US1**: depends on Foundational
- **US2**: depends on Foundational; extends US1's validator, prompt builder, chunk renderer, and reader (T050, T051, T054, T060) — start after those land
- **Evaluation Harness**: depends on US1 + US2 (two-pass pipeline with glossary). It comes straight after US2 because Principle X requires committed evaluation results before the US1 prompts count as merged, and before any later prompt or profile change (US4, US7)
- **US3**: depends on Foundational for import/boundaries; rendering a PDF unit uses US1's pipeline. Can run in parallel with US2 and the Evaluation Harness
- **US4**: depends on US1 (chunk renderer, reader) and on the Evaluation Harness (its prompt change must be evaluated)
- **US5**: depends on US1 (reader)
- **US6**: depends on US3 (PDF extraction, unit creation), US1 (`reader.js`, `keyboard.js`), and US2 (`panel.js`, T075)
- **US7**: depends on US1 (pre-read flags, reader, alignment), US2 (`panel.js`, T075), and the Evaluation Harness (its prompt change must be evaluated)
- **Polish**: depends on the stories it touches

### Story Dependency Graph

```text
Setup → Foundational ─┬─▶ US1 ─┬─▶ US2 ─┬─▶ Evaluation ─┬─▶ US4
                      │        │        │               └─▶ US7
                      │        ├─▶ US5  └─▶ US6 (panel)
                      │        └──────────▶ US6 (reader, keys)
                      └─▶ US3 ────────────▶ US6
                                         all ─▶ Polish
```

### Within Each User Story

- Tests and synthetic recordings first; they MUST fail before implementation
- Pure logic (validators, segmenter, matchers) → services (render, glossary, ingest) → routes → UI
- Story complete and checkpoint verified before the next priority

### Parallel Opportunities

- Setup: T002–T008 in parallel after T001
- Foundational tests T010–T018 in parallel after T009; implementation T020, T024, T026, T027, T034, T036, T037, T038 in parallel once T019/T021–T023 are in place
- US3 can proceed in parallel with US1, US2, and the Evaluation Harness after Foundational (different modules: `ingest/`, `boundaries.js`)
- US5 can proceed once US1 is done; US4 and US7 in parallel once the Evaluation Harness is done
- Evaluation data tasks (`eval/config.toml`, rubric, passages) can be prepared at any time after Setup
- All `[P]` test tasks within a story run in parallel

---

## Parallel Example: User Story 1

```text
# Tests and fixtures together:
Task: "T039 Alignment validator tests in tests/unit/test_alignment_validator.py"
Task: "T040 Text import tests in tests/unit/test_text_import.py"
Task: "T041 Prompt building tests in tests/unit/test_prompt_building.py"
Task: "T042 Cost estimate tests in tests/unit/test_cost_estimate.py"
Task: "T043 Synthetic recordings in tests/fixtures/recordings/us1_*.json"
Task: "T046 Row alignment UI test in tests/ui/test_rows_alignment.py"
Task: "T047 Hover UI test in tests/ui/test_hover.py"

# Then independent implementation files:
Task: "T049 Prompts in profiles/philosophy/prompts/"
Task: "T059 library.js and import.js"
```

## Parallel Example: User Story 3

```text
Task: "T089 tests/unit/test_pdf_extract.py"
Task: "T090 tests/unit/test_cleanup.py"
Task: "T091 tests/unit/test_boundaries.py"
Task: "T092 tests/integration/test_pdf_import_api.py"
Task: "T093 tests/ui/test_boundaries_ui.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Setup
2. Foundational (blocks everything)
3. US1 — pasted text, two-pass render, paired rows, hover
4. **STOP and VALIDATE**: quickstart.md section 2 steps 1–4 (minus glossary checks) with the offline suite green. The US1 prompts stay on the feature branch until the Evaluation Harness commits results and T087 merges to `main` (Principle X)

### Incremental Delivery

1. Setup + Foundational → app shell
2. + US1 → readable side-by-side MVP
3. + US2 → consistent, traceable terms (completes the P1 reading experience)
4. + Evaluation Harness → first committed results; T087 merges the feature branch to `main`
5. + US3 → real books via PDF (can be built in parallel with steps 3–4)
6. + US4, US5, US6 (P2) → control, focus mode, page checking
7. + US7 (P3) → background and sentence view
8. Polish

---

## Notes

- `[P]` = different files, no dependency on an incomplete task
- `[Story]` label maps each task to its user story for traceability
- Any edit to `profiles/philosophy/` must bump its version and ship with new `eval/results/` in the same change (Principle X). The initial 1.0.0 prompts written in US1 stay on branch `001-side-by-side-reader` and reach `main` only when T087 merges them together with their first results; later prompt changes (T105, T122) are merged only with their own results
- Never use `innerHTML` with source or model text; never put the API key anywhere but Credential Manager → server-side client
- Commit after each task or logical group; stop at any checkpoint to validate a story on its own
