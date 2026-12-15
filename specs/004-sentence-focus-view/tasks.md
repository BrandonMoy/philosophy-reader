---

description: "Task list for Sentence Focus View with Ambiguity Notes and Zoomable Context"
---

# Tasks: Sentence Focus View with Ambiguity Notes and Zoomable Context

**Input**: Design documents from `specs/004-sentence-focus-view/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md). Features 001–003 are in `main` (through commit `aa52a26`).

**Branch**: work directly on `main`; no feature branch (owner's decision).

**Tests**: Included. Constitution Principle XI requires failing tests **before** implementation of validation and caching; other behavior is tested first too because the reader sees it. The default test run is offline. Only the owner runs live, paid commands.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel with other [P] tasks of the same phase (different files, no unfinished dependency)
- **[Story]**: US1–US6, from spec.md
- **Owner**: done by the project owner, not the implementer
- Constrained fields are cited as `data-model.md Entity.field`

### What `main` changes for every task

- Requests are built from the **effective text** (`UnitContext.block_text`, `.sentence_text`, `.chunk_text`). Stored source offsets are in **original** block coordinates; `repair.effective` converts them for the reading view.
- A "part" of a paragraph is a **chunk**; its rendering is a **rendering version**.
- Migration `0005` is in, so `0006` is next. `model_calls` is not rebuilt: reuse purposes `background` and `preread` with new `prompt_id`s.
- Existing keys: `j` `k` rows, `J` `K` sentences, `f` self-test (001 "focus mode"), `v` sentence view, `1`–`7`, `a` `b` `c` `e` `g` `i` `o` `p` `r` `s` `x`, `[` `]` `{` `}`, `Space`, `+` `-` `0`, `?`, `Esc`.
- A reader UI module hooks in through `extensions` in `static/js/reader.js` and must be added to the import list in `renderReader`.
- Model and source text reach the page only through `textContent` or Text nodes; the CSP forbids style attributes.

---

## Phase 1: Setup

- [X] T001 [P] Create placeholder prompt files `profiles/philosophy/prompts/context_section.md`, `context_book.md`, and `preread_contents.md`: front matter with `id`, `version: 0.0.0`, `output_schema: context-output/1`, and a body saying the owner writes it (research R6; no instructions of our own)
- [X] T002 [P] Add `src/philreader/render/schemas/context-output.json` from [the contract](contracts/context-output.schema.json); it must pass `tests/unit/test_output_schemas.py`
- [X] T003 [P] Add `tests/fixtures/texts/focus_chapter.txt`: invented or public-domain text with a heading, a list-like sentence, several multi-sentence paragraphs, a paragraph long enough to split into parts, and one very long sentence

---

## Phase 2: Foundational (blocking prerequisites)

**Goal**: storage, settings, and a rendering call that returns a paragraph role and notes. The side-by-side view looks as before.

### Tests first

- [X] T004 [P] Write `tests/unit/test_migration_0006.py` (pattern of `test_migration_0005.py`): applies after `0005` on a database with 001–003 data; existing versions read a NULL role; the three new tables refuse UPDATE and DELETE outside document deletion; migration numbers are contiguous; add the tables to `tests/unit/test_db_immutability.py`
- [X] T005 [P] Write `tests/unit/test_note_validation.py`: a note resolves from `source_sentence` label and `source` quote to original-coordinate offsets, including on corrected text; a sentence outside the chunk, a quote not in the sentence, empty or over-long text, or an unknown kind drops the note, counts it, and never fails alignment or triggers repair; output without `notes` or `role_in_paragraph` still validates (research R1, R2)
- [X] T006 [P] Write `tests/unit/test_notes_repo.py`: insert and read notes per version; `delete_document` removes notes, context layers, and book maps and keeps `model_calls`
- [X] T007 [P] Write `tests/integration/test_settings_focus.py`: defaults and ranges of the new settings; `context.prefetch: true` with a zero limit is `422` ([contracts/http-api.md](contracts/http-api.md) "Settings")

### Implementation

- [X] T008 Write `src/philreader/db/migrations/0006_sentence_focus.sql` with update and delete guards as in `0005` (makes T004 pass): add `data-model.md RenderingVersion.role_in_paragraph`; create `rendering_notes` (`data-model.md RenderingNote.id`, `.rendering_version_id`, `.kind`, `.source_sentence_id`, `.char_start`, `.char_end`, `.text`, `.disputed`, `.ref_hint`, `.ref_unit_id`, `.ref_segment_id`, `.provenance_call_id`), `book_maps` (`data-model.md BookMap.id`, `.document_id`, `.version`, `.built_from_unit_ids`, `.text`, `.contents_survey`, `.survey_call_id`, `.created_at`), and `context_layers` (`data-model.md ContextLayer.id`, `.reading_unit_id`, `.first_source_sentence_id`, `.last_source_sentence_id`, `.level`, `.text`, `.model`, `.prompt_version`, `.input_hash`, `.source_text_sha256`, `.drawn_unit_ids`, `.book_map_id`, `.provenance_call_id`, `.created_at`)
- [X] T009 Create `src/philreader/db/repo/notes.py` and `src/philreader/db/repo/context.py`; add `role_in_paragraph` and notes to `insert_rendering_version` and `version_detail` in `src/philreader/db/repo/renderings.py`; add the three tables to `_DELETES` in `src/philreader/db/repo/documents.py` before the rows they reference (`context_layers` before `book_maps`) (makes T006 pass; depends on T008)
- [X] T010 [P] Add `data-model.md Settings.reader_layout`, `Settings.focus.dim_sentence`, `Settings.focus.dim_paragraph`, `Settings.focus.open_levels`, `Settings.overlays.notes`, `Settings.context.auto_limit_usd`, and `Settings.context.prefetch` to `src/philreader/server/routes_settings.py` (dotted keys use aliases, as `view.show_original` does) (makes T007 pass)
- [X] T011 Resolve `notes` and `role_in_paragraph` in `src/philreader/render/alignment.py` and `src/philreader/render/terms.py` into the validation result (`data-model.md RenderingNote.text`, `RenderingNote.ref_hint`, `RenderingVersion.role_in_paragraph`); remove the handling of the `ambiguities` output field, keeping stored `ambiguity` annotations readable; update `tests/unit/test_annotations.py` (makes T005 pass)
- [X] T012 Write tests first in `tests/unit/test_prompt_building.py`, `tests/unit/test_user_edit.py`, `tests/unit/test_cost_estimate.py`, and `tests/integration/test_quality_retry.py`: request hashes change with the new output contract; reader edits and sentence regeneration carry notes and role from the base version and ignore returned ones; retry and repair versions store their own; checks ignore note and role text; `dropped_notes` is recorded on the version's quality record; estimates use the larger output factor; change the `output_schema` assertion in `test_prompt_building.py` to require `/3` for `render_sentence` and accept `/2` or `/3` for `render_philosophy`, so the suite passes before and after T029 (research R4, R11)
- [X] T013 Switch to `rendering-output/3`: copy [the contract](contracts/rendering-output.schema.json) to `src/philreader/render/schemas/rendering-output.json`; describe `notes` and `role_in_paragraph` (and remove `ambiguities`) in `profiles/philosophy/prompts/render_output.md` version 2.0.0; in `render_sentence.md` set `output_schema` to `rendering-output/3`, replace rule 6 with "return empty notes and an empty role", and bump its version; update `render_repair.md` and `render_feedback.md` front matter; in `profiles/philosophy/profile.toml` set version 1.4.0 and add `context_effort = "low"` and `max_tokens_context = 2000`, read in `src/philreader/render/profiles.py`; store and carry notes and role in `src/philreader/render/chunk_render.py` and `edits.py`; record `dropped_notes` in `src/philreader/checks/run.py`; raise `OUTPUT_FACTOR` to 2.0 in `src/philreader/render/cost.py`; add the two fields to the synthetic responses in `tests/fixtures/recordings/` and re-key with `uv run python -m tests.fixtures.rehash`; `tests/integration/test_checks_api.py` and `tests/ui/test_checks_view.py` send `ambiguities`, so change them to store an old `ambiguity` annotation directly (makes T012 pass; depends on T009, T011)
- [X] T014 Extend `tests/integration/test_checks_api.py`, then send `role_in_paragraph` and `notes` from all three places a version is sent (`row_payload` in `src/philreader/server/routes_reading.py`, `relative_detail` in `render/chunk_render.py`, `chunk_relative` in `server/routes_rendering.py`) through `src/philreader/checks/view.py`, with chunk-relative effective offsets, null on stale rows and on 003 `ambiguity` annotations, per [contracts/http-api.md](contracts/http-api.md) (depends on T013)
- [X] T015 Make `tests/ui/conftest.py` set `reader_layout` to `side_by_side` before each existing UI test, so they keep testing that view once focus view is the default; add a fixture in `tests/conftest.py`, also used by `tests/ui/conftest.py`, that copies `profiles/` to a temporary folder with stand-in `1.0.0` bodies for the three context prompts, so no test depends on the owner's text (depends on T001, T010)

**Checkpoint**: new renderings carry a role and notes; all existing tests pass.

---

## Phase 3: User Story 1 - Read one sentence at a time in focus view (Priority: P1) 🎯 MVP

**Goal**: a single source column, one run at full contrast, the rendering in a panel, side-by-side one key away.

**Independent Test**: open a rendered chapter; move focus with keys and mouse; check dimming, panel content, and the toggle.

### Tests

- [X] T016 [P] [US1] Write `tests/ui/test_focus_view.py` per [contracts/ui-focus-view.md](contracts/ui-focus-view.md) "Layout", "Focus and dimming", and panel item 1, using `focus_chapter.txt`: focus view by default with the first sentence focused; `j`/`k`/arrows cross paragraphs; click focuses; the covered run is lit and the active sentence marked; the two dimming levels apply, persist, and `d` removes them; `w` keeps the sentence both ways; panel states for ready, failed, flagged, stale, and unrendered rows; 002 correction marks and page markers present; a very long sentence scrolls into view from its start

### Implementation

- [X] T017 [P] [US1] Create `src/philreader/static/js/focus-store.js`: focus state per data-model "Focus state", subscribers, next/previous sentence across rows, the covered run from the shown version's `covers` (research R8), and saving the position through `last_position`
- [X] T018 [US1] Create `src/philreader/static/js/focus-view.js`: the source column built with `buildSourceCell` from `reader.js` so corrections, page markers, and term underlines behave as in side-by-side; dimming through `--dim-sentence` and `--dim-paragraph` set on the view root (paragraph opacity on other paragraphs, sentence opacity only inside the focused one); keys `j` `k` `ArrowDown` `ArrowUp` and `d`; click to focus; redraw on stream events (depends on T017)
- [X] T019 [US1] Create `src/philreader/static/js/focus-panel.js` with the rendering block (labeled "Plain-English rendering — AI-generated", failure and Retry, flag wording, out-of-date line, offer to render), keeping it in step with the store; the existing `#side-panel` takes its place while open (depends on T017)
- [X] T020 [US1] In `src/philreader/static/js/reader.js`, choose the layout from `data-model.md Settings.reader_layout`, add key `w` and a toolbar toggle that keeps the sentence, and register side-by-side row keys only in side-by-side; relabel 001's toggle "Self-test mode" in `static/js/focus.js` (research R12), updating `tests/ui/test_focus_mode.py` (depends on T018, T019)
- [X] T021 [US1] Style the two-column focus layout, dimmed states, active-sentence mark, and `prefers-reduced-motion` (no transitions, no smooth scroll) in `src/philreader/static/css/reader.css` and `themes.css`, with the source column at about 62ch and nothing overlapping at 1366×768; add the dimming sliders to `src/philreader/static/js/settings.js` and the toolbar, using `data-model.md Settings.focus.dim_sentence` and `Settings.focus.dim_paragraph` (makes T016 pass; depends on T020)

**Checkpoint (MVP)**: a chapter can be read one sentence at a time.

---

## Phase 4: User Story 2 - See notes on ambiguity and special senses (Priority: P1)

**Goal**: notes anchored to words, labeled as interpretation, with cross-reference jumps.

**Independent Test**: focus sentences with each note kind; hover highlights the right words; a cross-reference jumps and returns.

### Tests

- [X] T022 [P] [US2] Write `tests/unit/test_references.py`: `§N`, a unit title, and a paragraph id of the current unit resolve; anything else gives no target; a target unit confirmed later resolves at read time (research R10)
- [X] T023 [P] [US2] Write `tests/integration/test_add_notes.py`: `rows_without_notes` counts ready, not reader-edited, not stale rows with no role; estimate then confirm (`409` otherwise); only those rows render; earlier versions are kept
- [X] T024 [P] [US2] Write `tests/ui/test_focus_notes.py` per contract panel item 2: kind, text, "Interpretation · AI-generated", "disputed"; hover and keyboard focus highlight the words; no notes shows nothing; the older-rendering line offers regeneration; cross-reference jump within and across units, and "Back" / `Backspace`; a 003 ambiguity annotation still appears, without a highlight; side-by-side shows the ambiguity marker after its source words, toggled by `6`

### Implementation

- [X] T025 [US2] Create `src/philreader/context/__init__.py` and `context/references.py`; set `data-model.md RenderingNote.ref_unit_id` and `RenderingNote.ref_segment_id` when notes are stored (`db/repo/notes.py`), resolve NULL ones at read time in `checks/view.py`, and send `ref` with its label (makes T022 pass)
- [X] T026 [US2] Add `POST /api/units/{id}/add-notes/estimate` and `…/add-notes` to `src/philreader/server/routes_rendering.py`, running through `src/philreader/render/jobs.py` (selection beside `render/rerender.py`), and return `rows_without_notes` from `unit_payload` (makes T023 pass)
- [X] T027 [US2] Add the notes block to `src/philreader/static/js/focus-panel.js`: highlight on hover and focus, the "Add notes (regenerate)" line per row and the chapter offer with its estimate dialog, cross-reference buttons, and the return stack in `focus-store.js` with "Back" and `Backspace` (depends on T025, T026)
- [X] T028 [US2] Draw the side-by-side ambiguity marker for `ambiguity` notes in `src/philreader/static/js/checks.js`, and style notes (distinct from the rendering by more than color, AA in both themes) in `reader.css` (makes T024 pass; depends on T027)
- [ ] T029 [US2] **Owner**: write `profiles/philosophy/prompts/render_philosophy.md` 2.0.0: replace rule 5's note conditions and the `ambiguities` text, say what each note kind and `role_in_paragraph` should contain (name sentences where their roles differ), set `output_schema` to `rendering-output/3`; then bump `profile.toml` and re-key recordings. Not needed for offline tests; needed for live note quality (SC-003; depends on T013)

**Checkpoint**: difficult words and readings are explained beside the sentence.

---

## Phase 5: User Story 3 - Zoom the context from sentence to book (Priority: P1)

**Goal**: collapsible levels below the rendering, loaded on demand, cached, and never paid for twice. This phase delivers *paragraph* and *section*; *book* arrives with US5.

**Independent Test**: expand each level, move away and back; check labels, anchors, price, and instant return with no new call.

### Tests

- [X] T030 [P] [US3] Write `tests/unit/test_context_service.py`: the section request holds the cached chapter block, outline, focused sentences, and relevant glossary entries; lookup by (level, first, last) returns the newest row with no call; regenerate adds a row; changed source text marks it as made from earlier text; concurrent identical requests make one call; a `0.0.0` prompt sends nothing; empty text is not stored; logged as purpose `background`, `prompt_id` `context_section` (research R6, R7)
- [X] T031 [P] [US3] Write `tests/integration/test_context_api.py` for both endpoints in [contracts/http-api.md](contracts/http-api.md) "Context levels": cached layer, estimate with `auto` against the limit, `estimate_required`, `estimate_expired`, `instructions_missing`, offline `503` while cached layers still read, and `context` in the unit payload
- [X] T032 [P] [US3] Write `tests/ui/test_focus_context.py` per contract panel item 3: collapsed by default; paragraph level shows the stored role with no request, or offers regeneration; section asks with a price, shows loading, then text with label and source anchor; return is instant; an open level never loads without a click or a limit; with a limit it loads after the focus rests; prefetch off by default, confirmed on enabling, at most the next two runs

### Implementation

- [X] T033 [US3] Create `src/philreader/context/service.py`: section request from `block_a` and `system_prompt("context_section")`, estimate, in-flight dedupe, execution through `render/cache.execute`, and storage of `data-model.md ContextLayer.level`, `.text`, `.model`, `.prompt_version`, `.input_hash`, `.source_text_sha256`, `.drawn_unit_ids`, `.first_source_sentence_id`, `.last_source_sentence_id` (both in one block), and `.provenance_call_id` (makes T030 pass)
- [X] T034 [US3] Create `src/philreader/server/routes_context.py` with the estimate and generate endpoints (reusing the `EstimateStore`), register it in `server/app.py`, and add `context` with `earlier_text` and `drawn_units` to `unit_payload` in `routes_reading.py` (makes T031 pass; depends on T033)
- [X] T035 [US3] Add the three collapsible levels to `src/philreader/static/js/focus-panel.js`, keeping open ones in `data-model.md Settings.focus.open_levels`; auto-load only at or under `Settings.context.auto_limit_usd` after 800 ms rest; *In the book* shows "not available yet" until US5 (depends on T034)
- [X] T036 [US3] Add prefetch of the section level for the next two runs to `focus-store.js` / `focus-panel.js` when `data-model.md Settings.context.prefetch` is on, and the limit and prefetch controls (with the confirmation showing the per-sentence estimate) to `src/philreader/static/js/settings.js` (makes T032 pass; depends on T035)
- [ ] T037 [US3] **Owner**: write `profiles/philosophy/prompts/context_section.md` 1.0.0 and bump `profile.toml`, re-keying recordings. Needed for live use only; tests use the stand-ins from T015

**Checkpoint**: a sentence can be understood in its paragraph and section.

---

## Phase 6: User Story 4 - A less dense page everywhere (Priority: P2)

**Goal**: controls only on hover or focus, one move line per paragraph, narrower lines.

**Independent Test**: with no hover or focus, no per-paragraph control exists in either view; line width is 65–75 characters.

- [X] T038 [P] [US4] Write `tests/ui/test_less_chrome.py`: no row actions, version arrows, page-image button, or background marker on load or with the pointer away, at 1600 and 900 px wide; they appear on hover and on `Tab` or `j`/`k`/click focus and are keyboard reachable; no arrows with one version; a split paragraph shows its move line once; measured characters per line are 65–75 in both views; 003 flag marks stay visible
- [X] T039 [US4] In `src/philreader/static/js/row-menu.js`, build the menu on `pointerenter`/`focusin` and remove it on leave, hide version arrows for a single version, and keep the row keys working without the DOM; make rows focusable and move DOM focus on `j`/`k` and click in `reader.js` (research R14; update `tests/ui/test_row_menu.py`)
- [X] T040 [P] [US4] Apply the same rule to the page-image button in `src/philreader/static/js/pages.js` and the background marker in `static/js/views.js`, updating `tests/ui/test_pages.py` and `test_background_and_sentence_view.py`
- [X] T041 [US4] Show the move line only on a paragraph's first part in `src/philreader/static/js/reader.js`; in `css/reader.css` remove the narrow-window rule that keeps `.row-menu` visible, and set `--measure` and spacing so lines measure 65–75 characters (makes T038 pass; depends on T039, T040)

**Checkpoint**: both views are quiet until asked.

---

## Phase 7: User Story 5 - Book-level context from what has been read (Priority: P2)

**Goal**: *In the book* from pre-read outlines and the contents, or an honest statement of what is missing.

**Independent Test**: with one unit pre-read the level names what is missing; after the contents pre-read it explains and lists its units.

### Tests

- [X] T042 [P] [US5] Write `tests/unit/test_book_map.py`: assembly from the latest ready outlines of the latest confirmed set in book order; a new version only on change; the survey is carried forward; built on request for documents pre-read earlier; the availability rule of data-model "BookMap", including a one-unit document (research R9)
- [X] T043 [P] [US5] Extend `tests/integration/test_context_api.py`: `409 book_material_missing` makes no call; the contents-survey estimate and confirm endpoints; then a book layer that stores its map and units; a finished pre-read adds a map version
- [X] T044 [P] [US5] Extend `tests/ui/test_focus_context.py`: what is missing and the offer; price confirmation; the explanation lists the units it draws on

### Implementation

- [X] T045 [US5] Create `src/philreader/context/book_map.py` for `data-model.md BookMap.version`, `.built_from_unit_ids`, `.text`, and the availability rule; rebuild from `src/philreader/render/preread.py` when a pre-read finishes and on a book request when out of date (makes T042 pass)
- [X] T046 [US5] In `src/philreader/context/service.py` add the contents survey (unit titles and heading blocks, `preread_contents`, purpose `preread`, stored in `data-model.md BookMap.contents_survey` and `BookMap.survey_call_id`) and the book request (book map, table of contents, unit outline, focused sentences) storing `data-model.md ContextLayer.book_map_id` and `ContextLayer.drawn_unit_ids`; add the endpoints and the `409` to `server/routes_context.py` (makes T043 pass; depends on T033, T045)
- [X] T047 [US5] Complete *In the book* in `src/philreader/static/js/focus-panel.js`: missing material, contents pre-read offer and confirmation, units drawn on (makes T044 pass; depends on T035, T046)
- [ ] T048 [US5] **Owner**: write `profiles/philosophy/prompts/context_book.md` and `preread_contents.md` 1.0.0, requiring that "returns" refer only to processed units or the contents; bump `profile.toml`, re-key recordings

**Checkpoint**: all three levels work.

---

## Phase 8: User Story 6 - Keyboard control (Priority: P3)

**Goal**: notes, context levels, and leaving focus without a mouse.

**Independent Test**: use each key and see its effect.

- [X] T049 [P] [US6] Write `tests/ui/test_focus_keys.py`: `n` shows and hides notes and persists; `z` opens paragraph, then section, then book, and `Shift+z` closes the widest open one; `Esc` closes a dialog or side panel first, else releases focus (no dimming, panel closed), and click or `j` focuses again; `?` lists every key of research R13
- [X] T050 [US6] Register `n`, `z`, `Z`, and `Escape` for the focus view in `src/philreader/static/js/focus-view.js` using `data-model.md Settings.overlays.notes` and `Settings.focus.open_levels`, with `released` in `focus-store.js` (makes T049 pass; depends on T027, T035)

**Checkpoint**: all focus-view functions work from the keyboard.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T051 [P] Extend `tests/unit/test_no_innerhtml.py` for the three `focus-*.js` modules, `tests/ui/test_untrusted_content.py` for note, role, and context text, and `tests/ui/test_keyboard_and_contrast.py` for keyboard reach and AA contrast of focused text and interpretive blocks in both themes
- [X] T052 [P] Add `tests/ui/test_focus_layout.py`: at 1366×768 every sentence of a long chapter can be focused with panel and controls covering no text (SC-005); with cached content, a focus move updates dimming and panel within 100 ms (SC-001); reduced motion has no transitions
- [X] T053 Add `expected_notes` (`[{kind, words}]`, per paragraph; `words` because YAML reads a bare `on` as true) to `specs/003-rendering-quality/contracts/eval-case.schema.json` and `src/philreader/evaluation/schemas/eval-case.schema.json`, score it in `src/philreader/evaluation/rendering_eval.py` (ids and counts only in results), test first in `tests/unit/test_rendering_eval.py`, and add it to one committed case in `eval/rendering_cases/`
- [X] T054 [P] Document the focus view, keys, notes, context levels, and cost settings in `README.md`; add one-line pointers from the 001 reading-view contract and the 003 spec's FR-022 to this feature
- [X] T055 Run `uv run pytest` offline and fix what fails; then walk [quickstart.md](quickstart.md) sections 1–5 (live calls are the owner's) and review the diff against constitution 2.0.0, confirming no copyrighted text or secret was added
- [ ] T056 **Owner**: run the evaluation on the new prompts (live cost): `uv run philreader eval seed`, `uv run philreader eval`, `uv run philreader eval --rendering`, with the §12 case in `tests/fixtures/local/eval/` carrying `expected_notes` for SC-003; commit the results; tick 003 T063, 001 T087, T105, T122 and 002 T057, which this covers. The feature is not complete before this (Principle X). For a separate 003 baseline, run the same commands from a checkout of `aa52a26`

---

## Dependencies & Execution Order

### Phases

- Setup → Foundational → user stories.
- US1 is the frame for every other UI story.
- US2 and US3 depend on US1 and not on each other.
- US4 depends only on Foundational, apart from sharing `reader.js` with US1.
- US5 builds on US3's context service and panel. US6 needs US2 and US3.
- Owner tasks (T029, T037, T048, T056) block live use and completion, not the offline work.

### Order set by shared files

- `static/js/focus-panel.js`: T019 → T027 → T035 → T036 → T047.
- `static/js/reader.js`: T020 → T039 → T041.
- `server/routes_reading.py`: T014 → T026 → T034.
- `context/service.py`: T033 → T046.
- `profile.toml` and recordings: T013, then each owner prompt task.

## Parallel Opportunities

- Setup: T001–T003 together.
- Foundational tests: T004–T007 together.
- US1: T016 with T017. US2: T022–T024. US3: T030–T032. US4: T038 with T040. US5: T042–T044. Polish: T051, T052, T054.

```text
US3 example: write T030 (unit), T031 (API), and T032 (UI) together, then T033 → T034 → T035 → T036.
```

## Implementation Strategy

1. **MVP**: Setup, Foundational, US1. A calmer reading view; renderings already collect notes and roles.
2. US2, then US3: the two kinds of help the reader asked for.
3. US4 (can be done earlier if wanted), US5, US6.
4. Polish, then the owner's evaluation run.

Commit after each task or small group, directly on `main`.
