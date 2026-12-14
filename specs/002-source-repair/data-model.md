# Data Model: Source Repair

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Research**: [research.md](research.md)

This document lists only what changes in the [001 data model](../001-side-by-side-reader/data-model.md).
Its conventions apply (ULID ids, half-open code-point offsets, sha256 of UTF-8 NFC, append-only tables with
no UPDATE, delete-guard triggers). Migration: `0004_source_repair.sql`.

## Overview

```text
Document 1─* QualityReport (append-only)
Document 1─* RepairRun (append-only) 1─* Correction (append-only)
Correction 1─* CorrectionDecision (append-only; newest wins)
Block 1─* Correction            (offsets are into the block's ORIGINAL text, which never changes)
Block 1─* FootnoteRef *─1 Block (kind = note)
Page  1─* MarginLocator *─1 Block
RenderingVersion  + source_text_sha256   (effective chunk text hash at render time)
```

`Block.text` and `SourceSentence` are **unchanged and still immutable**. The *effective text* of a block
is derived: the original text with every correction in force applied (see "Effective text" below).

## QualityReport *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK | |
| extraction_id | FK ExtractionRecord | Which extraction was scored |
| scorer_version | TEXT | Changes when signals or thresholds change |
| verdict | TEXT | `clean` \| `damaged` \| `unusable` |
| pages | JSON | `[{file_index, label, score, verdict, reasons:[{signal, count}]}]` |
| worst_pages | JSON | Up to 10 file indices, worst first |
| structure | JSON | `{footnote_markers_found, linked, unlinked, printed_page_paragraphs, total_paragraphs}` |
| created_at | TEXT | |

A new row is added when a document is scored on import, on first open of a pre-existing document, or after
re-extraction. The latest row is the current report. Scoring makes no model call (R1).

## RepairRun *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK | |
| pages | JSON | File indices covered (all damaged pages, or one page the reader chose) |
| estimate | JSON | What was shown and confirmed (range, groups, cached groups) |
| confirmed_at | TEXT | Required before any model call (FR-008) |
| status | TEXT | `running` \| `done` \| `partial` \| `failed` |
| group_results | JSON | `[{group, status, reason?, flagged_pages:[…]}]` |
| created_at, finished_at | TEXT | |

## Correction *(append-only)*

One proposed change, or one uncertain span, in one block.

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| repair_run_id | FK | |
| block_id | FK Block | |
| sentence_id | FK SourceSentence | The correction lies inside this sentence (R2) |
| orig_start, orig_end | INTEGER | Offsets into `Block.text`, inside the sentence; `orig_end > orig_start` |
| original | TEXT | `Block.text[orig_start:orig_end]`, stored for display and checking |
| replacement | TEXT NULL | New text. **NULL for an uncertain span** |
| suggestion | TEXT NULL | Optional model suggestion for an uncertain span; never applied |
| kind | TEXT | `misread` \| `run_together` \| `split_word` \| `stray_symbol` \| `other` |
| confidence | TEXT | `confident` \| `uncertain` |
| note | TEXT NULL | Short reason, e.g. "looked foreign or technical", "page over change limit". At most 200 characters (as in the output schema) |
| held_for_review | BOOLEAN | True for proposals from a page over the change limit; never in force |
| provenance_call_id | FK ModelCall | AI-generated (Principle II); the call log holds model, prompt version, hashes (Principle III) |
| created_at | TEXT | |

**Invariants** (tested): `original` equals the block's text at the range; the range lies inside one sentence;
two corrections of the same run that are both in force never overlap (a later proposal for the same span
supersedes an earlier one only if the span has no decision).

**Span identity**: `(block_id, orig_start, orig_end)`.

## CorrectionDecision *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| block_id | FK | |
| orig_start, orig_end | INTEGER | Same span identity as the correction it refers to |
| correction_id | FK Correction NULL | The correction this decided, when there was one |
| decision | TEXT | `accept` \| `reject` \| `edit` \| `leave` |
| replacement | TEXT NULL | Required for `edit`; for `accept` on an uncertain span it is the suggestion being accepted. NULL otherwise. Plain text, at most 500 characters (the API enforces the same limit) |
| author | TEXT | `reader` (typed or chosen by the reader) | `ai_suggestion` (a model suggestion the reader accepted; stays labeled AI-generated, Principle II). For `reject` and `leave`, `reader` |
| decided_at | TEXT | |

`leave` is for an uncertain span the reader marks as "leave as is" (clears the uncertain flag; changes no
text). A decision exists independently of corrections so a later repair pass cannot overwrite it (FR-018):
proposals whose span already has a decision are discarded when the pass stores its results.

## Status and "in force" (derived)

For a span, take the correction with the latest `created_at` and the decision with the latest `decided_at`.

| Correction | Latest decision | Status | In force? | Text used |
|---|---|---|---|---|
| confident fix, not held | none | **applied** | yes | `replacement` |
| confident fix, not held | `accept` | **accepted** | yes | `replacement` |
| any | `reject` | **rejected** | no | original |
| any | `edit` | **edited** | yes | decision `replacement` |
| uncertain | none | **uncertain** | no | original (marked) |
| held for review (page over the change limit) | none | **held** | no | original (page chip "Needs review") |
| held for review | `accept` ("apply anyway") | **accepted** | yes | `replacement` |
| uncertain | `accept` (suggestion) | **accepted** | yes | decision `replacement` |
| uncertain | `leave` | **left** | no | original (no longer flagged) |

## Effective text and offset map (derived, never stored as source)

`effective(block)` = original text with each in-force correction applied, left to right. The same pass
returns an **offset map**: a sorted list of `(orig_start, orig_end, eff_start, eff_end)` segments, used to convert
an offset in either direction. A function `effective_chunk_text(chunk)` slices the effective text by the chunk's
sentences (sentence spans are mapped through the offset map). Computation is cheap (a few hundred corrections per
chapter) and is cached per block in memory, invalidated on any decision or repair run.

## FootnoteRef *(immutable)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| block_id | FK Block | The body block holding the reference |
| offset | INTEGER | Offset in `Block.text` where the marker was (marker characters are no longer in the text) |
| marker | TEXT | `2`, `*`, `†`, `t`, `ii` … as it appears in the note |
| note_block_id | FK Block NULL | The `note` block; NULL when unlinked |
| linked | BOOLEAN | |

Created at extraction (extractor 1.2.0). The original surface (e.g. `Dasein2`) is kept in
`ExtractionRecord.footnote_markers` (R4), so the separation is reproducible and reversible.

## MarginLocator *(immutable)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| block_id | FK Block | |
| offset | INTEGER | Offset in the block where the marginal number sits |
| page_id | FK Page | |
| display | TEXT | e.g. `H. 54` |

Marginal pagination is its own table because `locators.scheme` has a CHECK that does not allow a new scheme
(R7).

## Changes to existing tables

| Table | Change |
|---|---|
| `extraction_records` | New JSON column `footnote_markers` (`[{page_index, block_seq, offset, original, marker}]`). `extractor_version` becomes `…1.2.0` for new extractions |
| `rendering_versions` | New nullable column `source_text_sha256`: hash of the effective chunk text at render time. NULL means the original text (rows from before this feature) |
| `model_calls` | `purpose` CHECK gains `'repair'`. SQLite cannot alter a CHECK, so the migration rebuilds the table (copy rows, recreate indexes and triggers, including the update-guard trigger and the unconditional delete trigger) and is covered by a migration test |
| `settings` | New keys: `repair.max_page_change` (default `0.15`), `view.show_corrections` (default `true`), `view.show_original` (default `false`) |
| Delete path | `documents.delete_document` also deletes `quality_reports`, `repair_runs`, `corrections`, `correction_decisions`, `footnote_refs`, `margin_locators`, with delete-guard triggers like the other tables. `model_calls` keeps surviving |

## State: rendering staleness (derived)

A rendering's **source version** (spec FR-015) is `source_text_sha256`: the hash of the effective chunk text it was made from, so any change to a correction in force yields a new version. A rendering is **stale** when `effective_chunk_hash(chunk) != coalesce(rendering.source_text_sha256, chunk.text_sha256)`.
A rendering **covers uncertain source** when its chunk contains a span with status *uncertain* (no decision).
Neither is stored; both are computed when a unit is loaded.

## Validation rules (summary)

1. Corrections lie in one sentence and match the stored original text.
2. Protected tokens (bracketed, non-Latin script, hyphenated coinages, glossary terms, recurring tokens)
   are never in a confident correction.
3. Edit-size bound per kind (R6).
4. A page whose proposals change more than `repair.max_page_change` of its words gets none applied.
5. Replacements are plain text.
6. No UPDATE or DELETE on any new table outside the document-deletion path.
