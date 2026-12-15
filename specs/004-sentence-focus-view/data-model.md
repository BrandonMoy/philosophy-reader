# Data Model: Sentence Focus View

Changes to the [001](../001-side-by-side-reader/data-model.md), [002](../002-source-repair/data-model.md), and
[003](../003-rendering-quality/data-model.md) models. All in `0006_sentence_focus.sql`. No table is rebuilt.

Names follow the repository: plural tables, `source_sentence_id`. A "part" of a paragraph is a **chunk**, and its
rendering is a **rendering version**, so the planned `rendering_part_id` is `rendering_version_id`. The planned
`ref_segment_id` is a **block** id (the constitution's "segment").

All new tables are append-only with update and delete guards, and join `delete_document`'s `_DELETES` list before
the rows they reference.

## RenderingVersion (changed)

| Column | Type | Rule |
|---|---|---|
| role_in_paragraph | TEXT NULL | Plain text, at most 400 characters. NULL = made before this feature: offer regeneration. Copied by reader edits and sentence regeneration |

## RenderingNote (`rendering_notes`, new)

| Column | Type | Rule |
|---|---|---|
| id | TEXT PK | |
| rendering_version_id | FK RenderingVersion | |
| kind | TEXT | `term_sense` \| `scare_quotes` \| `ambiguity` \| `etymology` \| `cross_reference` |
| source_sentence_id | FK SourceSentence | Must belong to the version's chunk |
| char_start, char_end | INTEGER | Block offsets in **original** text, as `term_occurrences.s_start/s_end`; converted to chunk-relative effective offsets when sent to the page |
| text | TEXT | Plain text, 1–300 characters |
| disputed | INTEGER 0/1 | Meaningful for `etymology` and `ambiguity` |
| ref_hint | TEXT NULL | As the model gave it, at most 100 characters; `cross_reference` only |
| ref_unit_id | FK ReadingUnit NULL | Resolved target |
| ref_segment_id | FK Block NULL | Resolved target paragraph; requires `ref_unit_id` |
| provenance_call_id | FK model_calls | The call that wrote the note. Kept when the note is copied to a later version |

`CHECK (char_end > char_start)`. Index on `rendering_version_id`. Model, prompt version, profile version,
parameters, and input hashes come from the call row (Principle III).

## ContextLayer (`context_layers`, new)

| Column | Type | Rule |
|---|---|---|
| id | TEXT PK | |
| reading_unit_id | FK ReadingUnit | |
| first_source_sentence_id, last_source_sentence_id | FK SourceSentence | The focused run; both in one block |
| level | TEXT | `section` \| `book`. The paragraph level is `role_in_paragraph` |
| text | TEXT | Plain text, non-empty |
| model | TEXT | Model served |
| prompt_version | TEXT | |
| input_hash | TEXT | The request hash |
| source_text_sha256 | TEXT | Effective text of the run; differs → shown as made from earlier text |
| drawn_unit_ids | TEXT JSON | Units the text draws on (FR-015); the current unit for `section` |
| book_map_id | FK BookMap NULL | Required for `book` |
| provenance_call_id | FK model_calls | |
| created_at | TEXT | |

The newest row for (level, first, last) is shown. Index on `(reading_unit_id, level, first_source_sentence_id)`.

## BookMap (`book_maps`, new)

| Column | Type | Rule |
|---|---|---|
| id | TEXT PK | |
| document_id | FK Document | |
| version | INTEGER | 1, 2, …; `UNIQUE (document_id, version)` |
| built_from_unit_ids | TEXT JSON | Pre-read units included, in book order |
| text | TEXT | Assembled outlines, headed by unit title. Built locally |
| contents_survey | TEXT NULL | Result of the contents pre-read; carried into later versions |
| survey_call_id | FK model_calls NULL | Set when `contents_survey` is |
| created_at | TEXT | |

Only units of the latest confirmed boundary set are included. A new version is inserted only when
`built_from_unit_ids`, `text`, or the survey differs from the latest one.

**Availability** (derived): `units >= 2 AND (contents_survey IS NOT NULL OR len(built_from_unit_ids) >= min(3, units))`.

## RenderingQuality (changed)

The `quality` JSON gains `dropped_notes`: the number of notes that did not resolve (research R2). It raises no flag.

## Settings (new keys)

| Key | Default | Range |
|---|---|---|
| `reader_layout` | `focus` | `focus` \| `side_by_side` |
| `focus.dim_sentence` | 0.55 | 0.2–1.0 |
| `focus.dim_paragraph` | 0.3 | 0.1–1.0 |
| `focus.open_levels` | `[]` | subset of `paragraph`, `section`, `book` |
| `overlays.notes` | true | |
| `context.auto_limit_usd` | 0 | 0–1; 0 = always ask |
| `context.prefetch` | false | requires a limit above 0 |

`view_mode` (paragraph/sentence) and `focus_mode` (self-test) keep their meaning within side-by-side.

## Focus state (browser only, not stored)

`{rowIndex, sentenceId, run: [ids], released, fullContrast, returnStack: [{unitId, sentenceId}]}`. The position is
saved through the existing `last_position` setting.

## State of a context level

```text
paragraph:  role stored → shown          | NULL → "Regenerate to add" 
section:    cached row  → shown          | none → ask (≈$) or auto under limit → loading → shown | error + retry
book:       material too thin → "what is missing" + offer contents pre-read; otherwise as section
any:        offline and not cached → "needs the network"; placeholder prompt → "instructions not written"
```
