# Data Model: Enforce Rendering Quality

Changes to the [001 model](../001-side-by-side-reader/data-model.md) and
[002's](../002-source-repair/data-model.md), which are merged. All in `0005_rendering_quality.sql`, after `0004`.
`model_calls` is not changed.

"Source sentence" text below means the **effective text** (the original with 002's corrections in force), which is
what the model is sent. Stored source offsets stay in original coordinates, as `term_occurrences` do.

## ExtractedBlock (changed)

| Column | Type | Rule |
|---|---|---|
| italics | TEXT (JSON list) NOT NULL default `[]` | Italic phrases in the block, extractor 1.4.0; empty for older extractions and pasted text. Part of the comparison that decides whether a re-extraction changed anything |

## GlossaryEntryVersion (changed)

| Column | Type | Rule |
|---|---|---|
| kind | TEXT NOT NULL default `term` | `term` \| `special_sense` \| `foreign` |
| confusable_with | TEXT (JSON list) NOT NULL default `[]` | Words that must not replace this one, each at most 80 characters |

- *Accepted* = current version has `state = active`. *Locked* = active and `origin = user`. Derived, not stored.
- Precedence rules are unchanged: the pre-read never overwrites a reader's `kind` or `confusable_with`.

## RenderingAnnotation (new, append-only)

What the model said about a version, beyond sentences and term occurrences.

| Column | Type | Rule |
|---|---|---|
| id | TEXT PK | |
| rendering_version_id | FK RenderingVersion | |
| kind | TEXT | `gloss` \| `reading` \| `ambiguity` \| `ordinary_sense` \| `not_foreign` |
| entry_version_id | FK GlossaryEntryVersion NULL | Required for `ordinary_sense` |
| source_sentence_id | FK SourceSentence NULL | Required for `gloss`, `reading`, `ambiguity` |
| rendered_sentence_id | FK RenderedSentence NULL | Required for `gloss`, `reading`, `ambiguity` |
| r_start, r_end | INTEGER NULL | Span of the words in the rendered sentence |
| word | TEXT NULL | The foreign word, as in the source. For `reading`, the damaged text exactly as the source has it. Required for `gloss`, `reading`, `not_foreign` |
| gloss | TEXT NULL | The gloss, the `read_as` value, or the ambiguity note, by kind. Plain text, at most 200 characters |

An annotation that does not resolve (wrong span, unknown entry) is dropped and logged. It never fails alignment;
the gloss check then reports what is missing, and a dropped `reading` is recorded under `unreported_reading` and flags the row. Provenance is the version's `provenance_call_id`.

## RenderingQuality (new, append-only)

One per version per checker version: `UNIQUE (rendering_version_id, checker_version)`.

| Column | Type | Rule |
|---|---|---|
| id | TEXT PK | |
| rendering_version_id | FK RenderingVersion | |
| checker_version | TEXT | Code constant; bumped when check behaviour changes |
| quality | TEXT JSON | The record below |
| created_at | TEXT | |

This is the spec's `rendering.quality`. It is a table rather than a column because `rendering_versions` cannot be
updated, and stored renderings have to get results too. The API returns it as the version's `quality`.

| `quality` field | Rule |
|---|---|
| overlap | Number, or null when waived |
| overlap_threshold | The setting at check time |
| waiver | null \| `very_short` \| `mostly_protected` |
| length_ratio | Rendering words / source words of the row. Reported only |
| missing_glosses | `[{word, entry_id?, source_sentence_id}]` |
| violations | `[{rule: missing\|case\|confusable, expected, found, source_sentence_id}]` |
| ordinary_sense | Entry ids declared ordinary |
| not_foreign | Words declared not foreign |
| flags | Subset of `too_close`, `missing_gloss`, `term_changed`, `unmarked_reading`, `unverified` |
| covers_uncertain | Boolean: the row overlaps a span 002 marks uncertain at check time |
| unreported_reading | `[{source, source_sentence_id, reason: unreported\|unplaced}]` (research R12). Any entry raises `unmarked_reading` |
| unglossed_entries | Entry ids present in the source whose glossary gloss is empty. Does not flag |
| inputs | `source_text_sha256`, `instructions_version` (null before `render_philosophy.md`), glossary version ids, confusables and word-list hashes |

`quality.flags = []` means clean. Changing the threshold or the glossary does not rewrite or recompute existing
rows.

## RenderingVersion (unchanged columns)

A quality retry is an ordinary AI version with `based_on_version_id` = the failed version and
`request.kind = 'quality_retry'`. Like every new version since 002, it records `source_text_sha256`. A version is
stale when that hash (or, if null, the chunk's `text_sha256`) differs from the current effective chunk text;
staleness is derived, never stored.

A version made from a single-sentence request records `reading` annotations for the new sentences and carries
over the annotations of the untouched ones, as it does term occurrences.

## State of a row

```text
alignment ok → check → clean ───────────────────────────────→ shown
                     └ failed → retry ─ aligned, clean ─────→ retry shown
                                      ├ aligned, failing ───→ retry shown, flagged
                                      ├ not aligned ────────→ first shown, flagged
                                      └ call failed ────────→ first shown, flagged + unverified
```

## Deletion

Both new tables have delete-guard triggers and are removed by `delete_document` only.

## Settings

`checks_overlap_threshold` (0.70, 0.20–0.95); `overlays.glosses` (true); `overlays.flags` (true).
