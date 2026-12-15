# Implementation Plan: Sentence Focus View with Ambiguity Notes and Zoomable Context

**Branch**: `main` (spec directory `004-sentence-focus-view`; no feature branch) | **Date**: 2026-12-14 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-sentence-focus-view/spec.md`

## Summary

A calmer default reading view with one sentence in focus, plus labeled interpretation around it:

1. **Focus view**: a single source column with dimming, and a panel with the rendering. Side-by-side stays as a
   toggle.
2. **Notes and paragraph role** returned by the existing paragraph rendering call (`rendering-output/3`), so they
   cost no extra request.
3. **Section and book levels**: small on-demand calls, stored and versioned.
4. **Book map**, assembled locally from pre-read outlines, with an optional contents pre-read.
5. **Less chrome** in every view: actions only on hover or focus, one move line per paragraph, narrower lines.

## Technical Context

**Language/Version**: Python 3.13 (uv-managed); plain ES2022 modules, HTML, CSS, no build step. As in
[001](../001-side-by-side-reader/plan.md).

**Primary Dependencies**: no new ones.

**Storage**: the existing SQLite file. `0006_sentence_focus.sql` adds `rendering_notes`, `context_layers`,
`book_maps`, and one column on `rendering_versions` ([data-model.md](data-model.md)). No table rebuild.

**Testing**: `uv run pytest`, offline with the socket guard; `FakeModelClient` and synthetic recordings; Playwright
UI tests. Live evaluation is a separate command.

**Target Platform**: Windows 11, the reader's Chromium-based browser, served on `127.0.0.1`.

**Project Type**: the same single-process local web application.

**Performance Goals**: focus move under 100 ms (browser only, from the unit payload); section and book levels
under 8 s uncached; paragraph level stored with the rendering.

**Constraints**: cached content never costs a call; no level loads without a click or a reader-set limit; prefetch
off by default; 1366×768 with nothing covering the text.

**Scale/Scope**: one user; units of a few hundred sentences; books of a few dozen units.

No "NEEDS CLARIFICATION" items remain ([research.md](research.md) R1–R14).

## Consistency with earlier features

Checked against `main` at `aa52a26`.

| Area | What is there | What 004 does |
|---|---|---|
| **Anchoring** | The model quotes; the app computes offsets | Notes do the same, not model-counted `char_start`/`char_end` (R1) |
| **Bad annotations** | Dropped and logged, never fail alignment | Same for notes (R2) |
| **Ambiguity** | 003 `ambiguities`, rare, no interpretation | Replaced by `ambiguity` notes with competing readings; old ones still shown. **Supersedes 003 FR-022** (R3) |
| **Names** | Plural tables; chunk and rendering version; `source_sentence_id` | `rendering_notes`, `context_layers`, `book_maps`; no "rendering part" ([data-model](data-model.md)) |
| **Provenance** | `provenance_call_id` → `model_calls` | Added to notes and layers, beside the planned `model`, `prompt_version`, `input_hash` |
| **Call purposes** | A `CHECK` list; adding one rebuilds the table | Reuse `background` and `preread` with new `prompt_id`s (R6) |
| **Versions** | Append-only; edits and sentence regeneration carry annotations | Notes and role are carried the same way (R4) |
| **Repair (002)** | Effective text; stored offsets in original coordinates; derived staleness | Notes and layers follow it |
| **Prompt files** | `profiles/philosophy/prompts/` | The context prompts go there, not in a top-level `prompts/` |
| **"Focus mode"** | 001: hide renderings, key `f` | Kept, relabeled "Self-test mode" (R12) |
| **Keys** | `j`/`k` rows, `J`/`K` sentences, `v` sentence view; `n` `z` reserved | Focus view rebinds `j`/`k`; adds `w`, `d` (R13) |
| **Controls** | Current row always shows its menu; always visible in narrow windows | Both removed (R14, FR-016, SC-007) |
| **Flags (003)** | Margin mark visible without hover | Kept: a warning, not a control (R14) |
| **UI tests** | Assume side-by-side is what opens | Shared fixture sets `reader_layout=side_by_side` for them |
| **Deletion** | Ordered `_DELETES` list | Three new tables added before what they reference |

### Outstanding from earlier features

The single full evaluation deferred by 001 T087, T105, T122 and 002 T057 is still unrun (003 T063 is unchecked,
and `eval/results/` holds only source-repair results), although 003 is merged. 004 changes the same prompts.
Recommended: the owner runs 003 T063 before the prompt switch, as a baseline; otherwise 004's run covers all of
it, and a regression cannot be attributed to 003 or 004.

## Prompt files (owner's work)

| File | Change | Blocks |
|---|---|---|
| `render_philosophy.md` | 2.0.0: remove rule 5's note conditions and the `ambiguities` wording; say what each note kind and `role_in_paragraph` should contain; keep interpretation out of the sentence text | Live quality of US2 and the paragraph level |
| `context_section.md`, `context_book.md`, `preread_contents.md` | Created as placeholders (version 0.0.0); hand-authored | US3 section and book, US5 |

Ours: `render_output.md` 2.0.0 (the two new fields, mechanically), `render_sentence.md` and `render_repair.md`
(schema version), `profile.toml` 1.4.0 (`context_effort = "low"`, `max_tokens_context`). A new system prompt also
means "Add notes" is a real call, not a cache hit.

## Constitution Check

*Checked against constitution 2.0.0, before research and again after design.*

| # | Principle | How this plan satisfies it | Status |
|---|---|---|---|
| I | Fidelity over Fluency | Rendering rules unchanged; notes, role, and levels are separate fields and blocks, anchored to source sentences, visually distinct, labeled "Interpretation · AI-generated". Ambiguity states readings without choosing. Fidelity evaluation re-run | ✅ |
| II | Source Immutable and Authoritative | No write path to source. Focus view is the source; the rendering is beside it. Corrections stay marked | ✅ |
| III | Traceability | Notes and layers carry their sentence span and a call row (model, prompt and profile version, parameters, input hashes). Alignment validator unchanged | ✅ |
| IV | Nothing Derived Is Destroyed | Append-only tables; regeneration adds versions; older renderings untouched | ✅ |
| V | Terms Are First-Class | Glossary handling unchanged; context calls receive the glossary entries relevant to the run | ✅ |
| VI | Local-First and Private | No new destination or remote asset; cached notes and levels read offline. The §12 case stays git-ignored | ✅ |
| VII | Cost-Aware | Estimate before each level unless under the reader's limit; bulk and contents pre-read confirmed; identical requests served from cache; every call logged; render estimates raised for the longer output. Prefetch is opt-in, confirmed on enabling, one sentence per call | ✅ |
| VIII | Simplicity | One process, one database, no dependencies; prefetch is an asyncio task | ✅ |
| IX | General Core, Specific Profiles | Note kinds are generic reading-aid categories; all genre guidance is in profile prompts. Contents, sections, and paragraphs map to units and blocks | ✅ |
| X | Prompts Are Code | Versioned files; schema and prompt bumps; evaluation recorded in the same change; `expected_notes` added to eval cases | ✅ |
| XI | Test-First | Failing tests first for note resolution, carry-over, book-map assembly and availability, reference resolution, layer lookup, caching, and cost gating | ✅ |
| XII | Reading Comes First | All keys in R13; text size unchanged; dimmed text restorable with `d`, focused text at AA; toggles for notes (`n`), levels (`z`), dimming (`d`); controls on hover or focus; single-sentence focus | ✅ |
| XIII | Windows-Native | `uv run` commands, `pathlib`; no new scripts | ✅ |
| XIV | Security | New endpoints behind the existing middleware; all model text via `textContent`, length-limited | ✅ |

**Gates**: PASS before research and after design. The unrun evaluation above is an earlier deferral by the owner;
004 is not complete before an evaluation run is recorded (tasks T056).

## Project Structure

### Documentation (this feature)

```text
specs/004-sentence-focus-view/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md
├── contracts/
│   ├── http-api.md, ui-focus-view.md
│   └── rendering-output.schema.json, context-output.schema.json
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/philreader/
├── db/
│   ├── migrations/0006_sentence_focus.sql
│   └── repo/ (notes.py, context.py new; renderings.py, documents.py changed)
├── context/                          # new package
│   ├── book_map.py                   # assembly, availability
│   ├── references.py                 # ref_hint → unit / block
│   └── service.py                    # requests, estimate, cache, prefetch, contents survey
├── render/
│   ├── schemas/ (rendering-output.json → /3; context-output.json new)
│   ├── alignment.py, terms.py        # resolve notes
│   ├── prompts.py, chunk_render.py, edits.py, rerender.py, preread.py, cost.py, profiles.py
├── checks/view.py                    # notes and role on every version sent
├── evaluation/rendering_eval.py      # expected_notes
├── server/ (routes_context.py new; routes_reading.py, routes_rendering.py, routes_settings.py, app.py)
└── static/
    ├── js/focus-store.js             # focus state, subscribers
    ├── js/focus-view.js              # column, dimming, keys
    ├── js/focus-panel.js             # rendering, notes, levels
    ├── js/ (reader.js, row-menu.js, views.js, pages.js, marks.js, focus.js, checks.js changed)
    └── css/reader.css

profiles/philosophy/  (profile.toml; prompts as in the table above)
tests/  (unit, integration, ui; rehashed recordings)
```

**Structure Decision**: extend the existing project. `context/` is separate from `render/` because it never makes
or changes a rendering. The focus view reuses the reader's source-cell decorators, so corrections, page markers,
and term underlines behave the same in both layouts.

## Complexity Tracking

No constitution violations.

## Risks and follow-ups

- **Role is per part, not per sentence** (R5). If it reads as too coarse on §12, a per-sentence field is a later
  schema bump.
- **Renderings get longer and dearer**: every render now also writes notes and a role line. Watch the logged
  output tokens in the evaluation run.
- **SC-003 rests on the instructions**, which are the owner's to write.
- **8 s for a cold section level** includes writing the chapter to the prompt cache; long chapters may miss it.
- **Book-level claims about where an idea returns** (US5-3) are limited by the input and the instructions, not
  verified by code.
- **Cross-reference links** exist only when the model's hint matches a `§` number, unit title, or paragraph id.
