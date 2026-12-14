# Implementation Plan: Detect Damaged Text Layers and Repair Source Text Visibly

**Branch**: `002-source-repair` (spec directory) | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-source-repair/spec.md`

## Summary

Feature 001 already extracts text, removes running headers and footnote blocks, and keeps page breaks as
locators. This feature adds what it lacks, under constitution 2.0.0 Principle II:

1. **Quality scoring** (local, free): per-page scores and a clean/damaged/unusable verdict on import, and on first
   open for documents imported earlier.
2. **Deterministic structural cleanup**: footnote markers fused to words are separated and linked at
   extraction (a new extractor version), page markers stop being drawn inside the text, marginal pagination is
   kept as its own locator, and printed-page inference tolerates OCR damage.
3. **A repaired-source layer**: corrections are recorded individually over the immutable extracted text, with
   confidence, and applied at once when confident (clarified). The text a reader or a rendering sees is the
   *effective text*, computed from the original plus the corrections in force. Sentence structure never changes,
   so alignments and chunks stay valid.
4. **A repair pass** (the only model call): text only, one estimate and one confirmation for all damaged pages,
   structured output validated by a deterministic checker that protects foreign words, coinages, Greek, and
   bracketed text, and holds back pages that would change more than about 15% of their words.
5. **Visibility and review**: quiet marks, original on hover, an original-extraction toggle, an optional review
   panel, and no step that blocks reading.
6. **Staleness by derivation**: each rendering records the hash of the text it was made from, so it is stale
   exactly when that text has changed. Renderings never repair text without a recorded, marked reading (003 R12).

## Technical Context

**Language/Version**: Python 3.13 (uv-managed); browser UI in plain ES2022 modules, HTML, and CSS, no build step,
as in [001 plan](../001-side-by-side-reader/plan.md). No new language or framework.

**Primary Dependencies**: no new runtime dependency is planned. Reuses `pymupdf`, `anthropic`, `pydantic`, `fastapi`.
New data file: a vendored English word list for scoring ([research R1](research.md)). Dev: existing `pytest`,
`playwright`.

**Storage**: the existing SQLite file. New migration `0004_source_repair.sql` adds `quality_reports`, `repair_runs`,
`corrections`, `correction_decisions`, `footnote_refs`, `margin_locators`, two columns, and rebuilds `model_calls`
to extend its `purpose` check ([data-model.md](data-model.md)).

**Testing**: `uv run pytest`, offline with the socket guard. Model calls replay from scrubbed recordings through
`FakeModelClient`. Damaged fixtures are generated from public-domain text with seeded damage and an answer key
([research R10](research.md)). A live repair evaluation is the separate command `uv run philreader eval --source-repair`.
A local-only test uses the reader's copyrighted scan if it is present in the git-ignored folder.

**Target Platform**: Windows 11, the reader's own Chromium-based browser, served on `127.0.0.1`.

**Project Type**: the same single-process local web application.

**Performance Goals**: scoring a 600-page document in under 5 s and a single page in under 50 ms (so scoring on open is
not noticed); effective-text computation for a 150-chunk unit under 100 ms with the in-memory cache; open a repaired
unit in under 1 s from local storage (as in 001). Repair itself is bounded by model latency and is shown with progress.

**Constraints**: scoring and structural cleanup make no model call and cost nothing. Repair makes no call without a
confirmed estimate. Only text leaves the machine, never page images (Principle VI). Offline reading of repaired
content. Marks and controls are toggleable, keyboard-operable, and meet WCAG AA. Nothing blocks reading.

**Scale/Scope**: one user; books of 300 to 600 pages; a damaged book may have 100 to 600 damaged pages, in groups of
about 1,500 words (a few hundred requests at most, each cached by content hash). Roughly 3 new UI surfaces: banner,
marks with popover, and the review panel.

All Technical Context items are resolved. No "NEEDS CLARIFICATION" items remain (see [research.md](research.md) R1–R12).

## Constitution Check

*GATE: must pass before Phase 0 research. Re-checked after Phase 1 design (result below). Checked against
constitution 2.0.0.*

| # | Principle | Check required by constitution | How this plan satisfies it | Status |
|---|---|---|---|---|
| I | Fidelity over Fluency | How fidelity is enforced and evaluated; every interpretive surface anchored, distinct, labeled | This feature adds no interpretive content. Renderings remain faithful paraphrases and gain a rule against silent source repair ([R9](research.md)); the repair prompt forbids normalizing spelling or translation choices and the validator blocks word swaps ([R6](research.md)). Evaluation: the damaged-text cases and `eval --source-repair` ([R10](research.md)) | ✅ Satisfied |
| II | Source Immutable and Authoritative | No write path to stored source text; source always visible; AI labels; corrections live in a repaired-source layer with marked, flaggable changes | `Block.text` and `SourceSentence` stay immutable. Corrections are a separate append-only layer; the original extraction stays viewable (`o` toggle, `original_text`); every correction is a marked change with its original in a popover; uncertain spans are flagged and left as extracted, never guessed; AI-proposed replacements are labeled AI-generated. Rendering consumes effective text and never repairs ([R2, R8, R9](research.md), [ui-repair-view.md](contracts/ui-repair-view.md)). Footnote-marker separation is an extraction step recorded with its original surface (extractor 1.2.0), like hyphenation joins | ✅ Satisfied |
| III | Traceability | Alignment and provenance per AI output; notes and interpretive layers carry a span and provenance | Each correction records block, sentence, and original offsets, and links to the `model_calls` row (model, prompt version, profile version, parameters, input hashes). Renderings record the effective-text hash they used. Sentence ids and chunks are unchanged, so alignments stay valid ([R2, R8](research.md), [data-model.md](data-model.md)). No notes or interpretive layers are added here | ✅ Satisfied |
| IV | Nothing Derived Is Destroyed | Append-only versions; extractor version + file hash; deletes only through the document-deletion path | `repair_runs`, `corrections`, `correction_decisions`, `quality_reports` are append-only. Status is derived from the latest decision; reader decisions are never overwritten by a later pass ([R3](research.md)). The original file and extractor version are retained; re-extraction keeps existing renderings. New tables get delete-guard triggers and join the whole-document deletion path; `model_calls` still survives it | ✅ Satisfied |
| V | Terms Are First-Class | Glossary entity with provenance and precedence | Glossary terms and approved forms are passed to repair and are protected tokens that repair may not change ([R6](research.md)). No glossary change | ✅ Satisfied |
| VI | Local-First and Private | Every outbound network call; ignore rules; fixtures' provenance | The only new outbound call is the repair request to the configured provider, text only, never page images (FR-012a). Browser traffic stays on its own origin (CSP unchanged). The word list is vendored. Damaged fixtures are generated from public-domain text; the reader's copyrighted scan stays in git-ignored `tests/fixtures/local/` and is skipped when absent | ✅ Satisfied |
| VII | Cost-Aware by Design | Estimate, confirmation gate, content-addressed cache key, call log | A repair estimate (range, groups, cached groups) and one confirmation precede any call (FR-008); `request_hash` caching means unchanged groups are free on a second pass; every call is logged as `purpose = 'repair'` with usage and cost. Scoring and structural cleanup are free ([R6](research.md)) | ✅ Satisfied |
| VIII | Simplicity | Processes and storage listed; extras justified | Still one process and one SQLite file. Repair reuses the in-process job queue. No new service, dependency, or storage engine. Nothing to add to Complexity Tracking | ✅ Satisfied |
| IX | General Core, Specific Profiles | No genre-specific core entities; behavior from profile data | The new entities (corrections, decisions, quality reports) are generic. The repair prompt and model choice live in the `philosophy` profile files; the damage signals and word list are language-level, not genre-level. Out-of-scope languages are not built | ✅ Satisfied |
| X | Prompts Are Code | Prompt and profile locations; eval set and results location | New `profiles/philosophy/prompts/repair.md`; edits to `render.md` and `render_sentence.md`; profile version bump. Evaluation: `eval/source_repair/` answer-keyed cases and `eval/results/` committed with each prompt or profile change ([R9, R10](research.md)) | ✅ Satisfied |
| XI | Test-First for Deterministic Logic | Tests before implementation for the named areas; offline test command | Tasks put failing tests before `ingest/quality.py`, the footnote-marker rules, `repair/validator.py`, `repair/effective.py` (effective text and offset map), correction decisions, and the caching behavior of repair. The live repair eval is a separate command; the default run is offline with recordings | ✅ Satisfied (enforced in tasks) |
| XII | Reading Comes First | Key bindings; size control; contrast; overlay toggles; hover/focus-only controls; single-sentence focus | Keys `o`, `5`, `[` `]` ([ui-repair-view.md](contracts/ui-repair-view.md)); marks are a toggleable overlay; marks and popover meet WCAG AA; the banner is dismissible and non-modal; row chips (stale, covers uncertain source) appear on hover or focus; no permanent per-paragraph control is added. Single-sentence focus is **not** part of this feature (it belongs to the focus-view feature) and nothing here prevents it | ⚠ Partially deferred: the single-sentence focus requirement is delivered by feature 004 (not applicable here because this feature adds no reading mode); all other XII checks are satisfied here |
| XIII | Windows-Native | Native script mechanism; tests with spaces, non-ASCII, long paths | New commands are `uv run philreader …` entry points (`eval --source-repair`). `pathlib` throughout. Fixtures for the damaged PDFs follow the existing naming (spaces, non-ASCII, long path) | ✅ Satisfied |
| XIV | Security of Secrets and Local Interfaces | Key server-side only; bind address and protections; sanitization | All new endpoints sit behind the existing Host/Origin/token middleware. Model output (replacements, notes, suggestions) is plain text, length-limited, and drawn with `textContent` only. Popovers and the review panel never use `innerHTML` (existing no-innerHTML test covers the new files). No secret enters recordings or logs | ✅ Satisfied |
| — | Workflow gates | Constitution Check, Complexity Tracking, eval results with prompt changes, offline tests, repository hygiene | This section; no Complexity Tracking entries; eval results committed with prompt changes; socket-guarded test run; no copyrighted text added | ✅ Satisfied |

**Pre-design gate**: PASS (no unjustified violations).

**Post-design re-check (after Phase 1)**: PASS. The design adds no process, storage engine, outbound destination,
or genre-specific core field. The one thing worth watching is the `model_calls` rebuild in migration `0004`: it is a
risk to the call log (which must survive document deletion), not a principle violation, and a migration test
covers it ([data-model.md](data-model.md)).

## Project Structure

### Documentation (this feature)

```text
specs/002-source-repair/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output (changes to the 001 model)
├── quickstart.md        # Phase 1 output
├── contracts/
│   ├── http-api.md              # additions to the 001 API
│   ├── ui-repair-view.md        # additions to the 001 reading view
│   └── repair-output.schema.json
├── checklists/requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks, not created here)
```

### Source Code (repository root)

Existing 001 layout, with these additions and changes (marked **new** or **changed**):

```text
src/philreader/
├── db/
│   ├── migrations/0004_source_repair.sql       # new
│   └── repo/
│       ├── quality.py                          # new: quality_reports
│       ├── corrections.py                      # new: runs, corrections, decisions, status derivation
│       └── documents.py                        # changed: delete path covers new tables
├── ingest/
│   ├── quality.py                              # new: page signals, scores, verdicts (R1)
│   ├── wordlist.txt                            # new: vendored public-domain word list
│   ├── footnote_markers.py                     # new: fused-marker separation and linking (R4)
│   ├── cleanup.py                              # changed: call marker separation; keep margin numbers (R4, R7)
│   ├── pagelabels.py                           # changed: OCR-tolerant folio inference (R7)
│   ├── locators.py                             # changed: margin locators
│   └── pdf_import.py                           # changed: extractor 1.2.0; score on import; re-extract path
├── repair/                                     # new package
│   ├── effective.py                            # effective text + offset map (R2, R8)
│   ├── groups.py                               # build repair groups from damaged pages
│   ├── request.py                              # repair request building, protected-token list
│   ├── validator.py                            # deterministic proposal checks, page budget (R6)
│   ├── run.py                                  # job: estimate, call, validate, store
│   └── cost.py                                 # estimate for repair groups (uses render/cost.py)
├── render/
│   ├── prompts.py                              # changed: build input from effective chunk text
│   ├── chunk_render.py                         # changed: record source_text_sha256
│   └── client.py / cache.py                    # changed: purpose 'repair'
├── server/
│   ├── routes_repair.py                        # new: quality, repair, corrections
│   ├── routes_reading.py                       # changed: effective text, marks, margin locators, stale flags
│   └── routes_settings.py                      # changed: three new keys
└── static/
    ├── css/reader.css                          # changed: marks, popover, margin markers, banner
    └── js/ (repair.js new: banner, marks, popover, review panel; pages.js changed: margin markers only;
             reader.js changed: effective text and original toggle; keyboard.js changed: o, 5, [ ])

profiles/philosophy/
├── profile.toml                                # changed: [repair] table, version bump
└── prompts/ (repair.md new; render.md, render_sentence.md changed)

eval/
├── source_repair/                              # new: answer-keyed synthetic damaged passages
└── results/                                    # committed results per prompt/profile version

tests/
├── fixtures/ (make_pdfs.py changed: damaged-OCR PDF variants; damage.py new: seeded damage + answer key;
│              local/ git-ignored)
├── unit/ (test_quality_score, test_footnote_markers, test_effective_text, test_repair_validator,
│          test_corrections_repo, test_pagelabels changed, test_db_immutability changed, test_migration_0004)
├── integration/ (test_repair_api, test_render_from_effective, test_reextract_keeps_renderings)
├── ui/ (test_repair_view: markers never text, marks, hover original, o toggle, banner, review panel)
└── local/                                      # new: skipped unless tests/fixtures/local/ exists
```

**Structure Decision**: extend the existing single Python project. Repair gets its own package (`repair/`) because
it is a distinct pipeline (propose, validate, store, apply) used by both the server and the evaluation, while
scoring and marker separation belong to `ingest/` with the other deterministic extraction steps. No new project,
service, or build step.

## Complexity Tracking

No constitution violations to justify. (The in-process job queue and Playwright were already justified in the
[001 plan](../001-side-by-side-reader/plan.md) and are reused.)

## Risks and follow-ups

- **Word-list scoring will misjudge some pages** (heavy Latin/Greek/German, poetry, tables). Mitigation: the
  "recurring token" rule, a labeled fixture set, thresholds tuned to SC-003, and reports that list reasons rather
  than just a score. A wrong "damaged" verdict only offers a repair; it never changes text on its own.
- **Re-extraction and existing renderings** (R12): marker separation needs a new extractor version, and the
  re-extract path rebuilds blocks. The task list must start with a test that no rendering is lost and block ids carry
  forward as 001's `carried_forward` already intends; if they do not, marker separation for old documents is
  deferred and only new imports get it.
- **Page-over-limit pages** (15%): some severely damaged books will have many held pages. The review panel offers
  "Apply them anyway" per page; whether to offer it for all held pages at once is deferred.
- **Prompt changes need evaluation** (Principle X): `render.md` and `render_sentence.md` edits bump the profile and
  require committed results from the 001 evaluation set plus the damaged-text cases.
- **Interaction with feature 003 (rendering quality)** will be checked when 003 is planned: its overlap and term
  checks must run against effective text, and its protected-term set and this feature's protected tokens
  should share one list. That list is a shared module (`repair/request.py` today) and should move when 003 needs it.
- **Reader-typed corrections and accepted suggestions** are stored on the decision row with an `author` (`reader` or `ai_suggestion`, see data-model.md `CorrectionDecision.author`);
  the UI labels reader text "Edited by you" and accepted model suggestions AI-generated.
