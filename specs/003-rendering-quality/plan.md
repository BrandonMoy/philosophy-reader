# Implementation Plan: Enforce Rendering Quality

**Branch**: `003-rendering-quality` | **Date**: 2026-12-13 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-rendering-quality/spec.md`

## Summary

001 validates that a rendering is aligned; nothing checks that it is plain English, glosses what needs glossing,
or keeps the author's terms. This feature adds:

1. **Local checks** (free, deterministic) on every rendering: source overlap, missing glosses, term violations,
   length ratio, with an automatic overlap waiver.
2. **One feedback retry**, listing the failed checks, when a check fails; then the result is stored and flagged.
   Both attempts are kept as versions.
3. **Glosses as data**, drawn beside their term. Glossary terms use the glossary's own gloss; foreign words use a
   gloss the model returns.
4. **Catch-up for stored renderings**: checked locally on open, with a confirmed re-render of the failing ones.
5. **An evaluation score** for hand-written cases, including the git-ignored §12 case.

It builds on feature 002, which is merged into `main` (through commit `9881f5a`): every check reads the text the
rendering was made from, which is 002's effective text. 002 left the full rendering evaluation to be run once,
after this feature ([tasks.md](tasks.md) T063).

## Technical Context

**Language/Version**: Python 3.13 (uv-managed); browser UI in plain ES2022 modules, HTML, CSS, no build step. As
in [001](../001-side-by-side-reader/plan.md).

**Primary Dependencies**: one new runtime dependency, `pyyaml` (the neighboring-term list and the evaluation
cases are YAML). One new vendored data file: an English word list for the foreign-word check.

**Storage**: the existing SQLite file. New migration `0005_rendering_quality.sql`, after 002's `0004`: two append-only tables
(`rendering_quality`, `rendering_annotations`), two columns on `glossary_entry_versions`, and one on
`extracted_blocks` for italic phrases ([data-model.md](data-model.md)). `model_calls` is **not** rebuilt again.

**Testing**: `uv run pytest`, offline with the socket guard. Retry behaviour is tested with `FakeModelClient`
responders and synthetic recordings. Live scoring is the separate command `uv run philreader eval --rendering`.

**Target Platform**: Windows 11, the reader's own Chromium-based browser, served on `127.0.0.1`.

**Project Type**: the same single-process local web application.

**Performance Goals**: checking one rendering under 20 ms; catch-up check of a 150-row unit under 1 s on first
open, and no measurable cost after that.

**Constraints**: checks make no model call. A retry is at most one per rendering. A bulk re-render makes no call
without a confirmed estimate. Retries are included in every estimate. No copyrighted text is committed,
including in result files.

**Scale/Scope**: one user; units of up to a few hundred rows; glossaries of up to a few hundred entries.

No "NEEDS CLARIFICATION" items remain ([research.md](research.md) R1–R14). The owner has written
`render_philosophy.md` ([below](#render_philosophymd)).

## `render_philosophy.md`

`profiles/philosophy/prompts/render_philosophy.md` (version 1.0.0, written by the owner) holds the instructions
sent with every paragraph rendering. It replaces `render.md`. `render_sentence.md` (one sentence, which gains
the reported-reading rule) and `render_repair.md` (alignment) stay. It has the front matter, Terms, and Alignment rules the app needs. Its
`output_schema` line moves to `rendering-output/2` with the switch.

Its version is recorded in every paragraph rendering's `input_hashes` as `instructions_version` and in the
quality record. The cache key already covers its text.

**Settled with the owner** (the file is updated to match):

- Glosses go in output fields, never in the sentence text.
- Clearly damaged text is read as intended, and every such reading is reported and marked (research R12).
- Ambiguity is noted only when the wording itself can be read two ways, the rendering cannot settle it without
  adding to the source, and nothing else in the chapter does (research R13). Notes are drawn beside the words.

Forward pointers (the file's rule 6, "the next sentences name these parts") are still written in the sentence
text. The file's order-preserving alignment is stricter than the validator, which still allows reordering; that
is compatible.

**Damaged text** (research R12): 002's FR-016 allows a paragraph or single-sentence rendering to read damage if
the reading is recorded and marked, which this feature builds (the owner extended it to single sentences, so
both behave the same). `render_sentence.md` changes to the same rule, in the same task as the switch to
`render_philosophy.md`.

## Building on feature 002 (source repair, merged)

Checked against `main` at `9881f5a`.

| Area | What is there | What 003 does |
|---|---|---|
| **Request text** | `UnitContext.block_text`, `.sentence_text`, `.chunk_text` return the effective text | Checks read these. Uncertain spans come from `effective_block(...).marks` |
| **Validator text** | `ChunkContext` holds the effective text and an offset map (`9881f5a`). Quotes are checked against what the model saw; term offsets are stored in original coordinates and converted by `localize_terms` | Annotations (T013) match the same way. Glosses travel with every place a version is sent (T035) |
| **Render prompts** | `render.md` and `render_sentence.md` 1.1.0, both "render as written"; profile 1.2.0; a test asserts that wording for both | `render_philosophy.md` replaces `render.md`; it and `render_sentence.md` take the reported-reading rule. Profile goes to 1.3.0 |
| **Output schemas** | `rendering-output` is still version 1; a test rejects keywords the API refuses (length and count limits) | `rendering-output/2` passes that test; length limits are enforced in the app |
| **Rendering versions** | `rendering_versions.source_text_sha256` (null on older rows), written on render, regenerate, and reader edit. Staleness is derived in `routes_reading.py`, never stored | Retries write it too. Catch-up skips stale rows with the same comparison. A stale rendering keeps any stored check result; one never checked stays unchecked |
| **Migrations** | `0004_source_repair.sql`; the runner supports a `foreign_keys=off` header for table rebuilds | `0005` only creates tables and adds columns, so no header |
| **Deletion** | `delete_document` has an ordered `_DELETES` list | New tables go before the rows they reference |
| **Model-call log** | `model_calls` gained `repair` | Quality retry stays `render_repair` with `prompt_id = 'render_feedback'`; no rebuild |
| **Extractor** | Already `philreader-extract 1.3.0`; the library offers "Update text structure" below 1.2; re-extraction reports no change when kind, text, and page match | Italics are 1.4.0, join that comparison, and raise the offer's threshold |
| **Protected tokens** | Predicates in `repair/validator.py`; the selection in `repair/cost.py` over `ingest/quality.recurring_tokens` | [Below](#shared-protected-token-module) |
| **Word list** | `ingest/wordlist.txt`, about 6,400 words, for page scoring | Too small for foreign-word detection; 003 vendors its own (research R10) |
| **Reader UI** | Modules hook in through `extensions` in `reader.js`. `marks.js` owns marks, chips, and the out-of-date line. Keys `o` `5` `a` `x` `{` `}`; `[` `]` stay version keys | `checks.js` is a new module using the same hooks; keys `6`, `7`, and `i` are free |
| **Eval runner** | `eval --source-repair` is a separate path; `eval` itself grades the first AI version (from effective text), and the previous-result lookup skips source-repair files | Grades the shown version; `eval --rendering` writes to a subfolder. The damaged-text cases 002 T057 names are not built (T065) |

**Bulk offers** never count the same row: 003's "render failing rows again" leaves out stale rows, which 002's
"N renderings out of date" covers. **Corrections and decisions** never trigger a check, a retry, or any call.

### Shared protected-token module

**`src/philreader/glossary/protected.py`** is where term protection lives; `checks/` and `repair/` may both import
it, and neither imports the other.

- It is pure: text, glossary entries, and uncertain spans in; categorised tokens out. No database, no `repair/`,
  `ingest/`, or `render/` imports.
- Categories are returned separately (`glossary_forms`, `bracketed`, `non_latin`, `hyphenated_coinages`,
  `capitalized_terms`). Checks protect `glossary_forms`, `hyphenated_coinages`, `capitalized_terms`, and treat
  `bracketed` and `non_latin` as foreign words.
- The script and hyphenation predicates move here from `repair/validator.py`. Repair's selection, including its
  recurring tokens, stays where it is, so 002's behaviour and tests do not change.

## Constitution Check

*Checked against constitution 2.0.0, before research and again after design.*

| # | Principle | How this plan satisfies it | Status |
|---|---|---|---|
| I | Fidelity over Fluency | The alignment validator still gates every version, including retries. The feedback prompt forbids adding examples, critique, or content to lower overlap (FR-017). Glosses and ambiguity notes are a separate layer: anchored to a source sentence, muted, labeled, never part of the rendering text. An ambiguity note reports the source's wording, not an interpretation. Evaluation scores claims kept and forbidden substitutions | ✅ |
| II | Source Immutable and Authoritative | No write path to source text. A reading of damaged text is never implicit: it is recorded and marked. Italic phrases are recorded at extraction, never edited. Checks read only. Glosses carry an AI-generated label, or "your gloss" for reader-written ones | ✅ |
| III | Traceability | Foreign-word glosses and sense declarations are stored per version with their source sentence and inherit the version's call provenance. Check results record checker version, source hash, glossary versions, and threshold | ✅ |
| IV | Nothing Derived Is Destroyed | New tables are append-only with delete guards and join the document-deletion path. Retries and re-renders add versions; nothing is overwritten | ✅ |
| V | Terms Are First-Class | Protected forms come from the glossary; a reader's version wins; glosses for glossary terms come from the glossary, so they are consistent across the document | ✅ |
| VI | Local-First and Private | No new outbound destination. The word list is vendored. The §12 case stays in git-ignored `tests/fixtures/local/`; result files hold ids and counts, never passage or rendering text | ✅ |
| VII | Cost-Aware | Checks are free. Estimates include retries. Bulk re-render needs a confirmed estimate. Requests are cached by content; a retry differs from the first request, so it cannot replay the failed output | ✅ |
| VIII | Simplicity | One process, one database, one small dependency (`pyyaml`). Retry runs inside the existing render job | ✅ |
| IX | General Core, Specific Profiles | Neighbouring-term pairs are a profile YAML file plus glossary data; no philosophy-specific code path | ✅ |
| X | Prompts Are Code | Owner's `render_philosophy.md`; new `render_output.md`, `render_feedback.md`; edited `preread.md`; profile version bump; evaluation results committed with them. 002's deferred run is folded into this one, and 003 is not merged before it (T063) | ✅ |
| XI | Test-First | Failing tests first for protected extraction, overlap, gloss and term checks, the retry decision, annotation validation, and caching of retries | ✅ |
| XII | Reading Comes First | Key `6` toggles glosses and key `7` the flags; key `i` opens the current row's check results (hidden by default). The flag is a margin mark, adds nothing to the text, and shows its wording on hover or focus. The re-render offer is one dismissible header line. Single-sentence focus belongs to feature 004 | ✅ |
| XIII | Windows-Native | New commands are `uv run philreader …`; `pathlib` throughout; case files with spaces and non-ASCII names are tested | ✅ |
| XIV | Security | New endpoints sit behind the existing Host/Origin/token middleware; gloss and feedback text are drawn with `textContent` only and length-limited | ✅ |

**Gates**: PASS before research and after design. No violations in this feature. `main` already carries prompt
changes without a full evaluation (the owner's deferral); T063 closes that.

## Project Structure

### Documentation (this feature)

```text
specs/003-rendering-quality/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/
│   ├── http-api.md
│   ├── ui-checks.md
│   ├── rendering-output.schema.json
│   └── eval-case.schema.json
└── checklists/requirements.md
```

### Source Code (repository root)

```text
src/philreader/
├── glossary/
│   ├── protected.py                    # new: shared protected-token extraction
│   ├── english_words.txt               # new: vendored word list (+ README with licence)
│   └── service.py                      # changed: kind, confusable_with
├── checks/                             # new package, pure except run.py
│   ├── overlap.py                      # word trigram overlap, waiver, length ratio
│   ├── foreign.py                      # foreign-word candidates: brackets, italics, word list
│   ├── glosses.py                      # missing glosses, first occurrence per paragraph
│   ├── terms.py                        # violations per rendered sentence vs its aligned source
│   ├── readings.py                     # unreported and unplaced readings of damaged text
│   ├── feedback.py                     # results → retry feedback text
│   └── run.py                          # check a version, store, catch-up for a unit
├── db/
│   ├── migrations/0005_rendering_quality.sql
│   └── repo/ (quality_checks.py new; glossary.py, documents.py changed)
├── repair/validator.py                 # changed: token predicates move to glossary/protected.py
├── render/
│   ├── terms.py                        # changed: resolve annotations like terms
│   ├── schemas/rendering-output.json   # changed: glosses, ordinary_sense
│   ├── alignment.py                    # changed: resolve annotations (never fails alignment)
│   ├── prompts.py                      # changed: output contract block, feedback request
│   ├── chunk_render.py                 # changed: check → retry once → choose shown version
│   ├── edits.py                        # changed: carry annotations across reader edits
│   └── cost.py                         # changed: retry allowance
├── evaluation/rendering_eval.py        # new
├── ingest/ (pdf_extract.py, pdf_import.py changed: italic phrases, extractor 1.4.0)
├── server/ (routes_reading.py, routes_rendering.py, routes_settings.py, routes_glossary.py changed)
└── static/ (js/checks.js new; reader.js, panel.js, row-menu.js, library.js, css/reader.css changed)

profiles/philosophy/
├── profile.toml                        # version bump
├── confusables.yaml                    # new
└── prompts/ (render_philosophy.md from the owner, replaces render.md; render_output.md,
             render_feedback.md new; preread.md changed)

eval/
├── rendering_cases/                    # new: public-domain or synthetic YAML cases
├── damaged/                            # new: damaged-text cases for `philreader eval`
├── rubric_claims.md                    # new: judges' claim rubric
└── results/rendering/

tests/
├── unit/ (test_protected, test_overlap, test_gloss_check, test_term_check, test_annotations,
│          test_feedback, test_foreign_words, test_italics, test_quality_repo, test_migration_0005, test_rendering_eval)
├── integration/ (test_quality_retry, test_checks_api, test_rerender_failed)
├── ui/test_checks_view.py
└── fixtures/local/eval/                # git-ignored: the §12 case (YAML)
```

**Structure Decision**: extend the existing project. `checks/` is its own package because the live app, the
catch-up pass, and the evaluation all use it, and it must not depend on how a rendering was requested.

## Complexity Tracking

No constitution violations.

## Risks and follow-ups

- **SC-003 depends on the instructions.** Today's `render.md` says to stay close to sentences that are already plain.
  Until `render_philosophy.md` replaces it the median overlap target may be missed and retries will be frequent. Estimates
  assume a 50% retry rate.
- **The output contract is a prompt.** The model can only return glosses and sense declarations if it is told to.
  `render_output.md` holds that and nothing about style. The owner has confirmed that it does not count as
  writing the rendering instructions (FR-016).
- **Term checks are deterministic and will sometimes be wrong**: a pronoun standing in for a capitalized term is
  flagged; a swap the pair list does not name is missed. The wrong flag costs one retry. Thresholds and lists are
  data and can be tuned from §12 results.
- **Foreign-word detection is noisy by nature**: emphasis italics, editorial brackets, and rare English words
  are candidates too. The model can declare a candidate not foreign, so noise costs prompt tokens rather than
  retries. A wrong declaration hides a missing gloss; it is listed in the quality record.
- **Italics need a PDF that records them.** Scanned books with an OCR text layer usually do not. Books imported
  earlier need the re-extract action, and get italics only in chapters confirmed from the new extraction.
- **Glossary edits do not re-check old renderings.** A check result records the glossary versions it used;
  Regenerate picks up new entries.