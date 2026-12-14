# Data Model: Side-by-Side Reader

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Research**: [research.md](research.md)

> Feature 002 adds quality reports, repair runs, corrections, decisions, footnote refs, and margin locators over this
> model without changing blocks or sentences: see [specs/002-source-repair/data-model.md](../002-source-repair/data-model.md).

> Feature 003 adds rendering annotations, check results, glossary kinds, and italic phrases:
> see [specs/003-rendering-quality/data-model.md](../003-rendering-quality/data-model.md).

Storage is one SQLite database (`%LOCALAPPDATA%\PhilosophyReader\app.db`) plus retained original
files. The core entities are generic (Principle IX): *document → reading units (hierarchical) →
blocks → chunks → sentences*, with **locators** for display positions. Pages are one kind of locator;
verse or line numbers could be another later. Nothing genre-specific is stored in the core. Behaviour
specific to philosophy comes from the rendering profile (files in the repository, referenced by id and version).

## Conventions

- **IDs**: `TEXT` ULIDs, so they sort by creation time.
- **Offsets**: Unicode code-point offsets into a block's immutable `text`, half-open `[start, end)`.
- **Hashes**: `sha256` hex of the canonical form (UTF-8, NFC).
- **Immutable** tables have no UPDATE path in the repository layer. **Append-only** tables accept
  INSERT only, and the latest version is found by `created_at`/`seq`. **Pointer** columns
  (e.g. `shown_version_id`) record the user's selection. They change which version is shown and never
  destroy anything (Principle IV).
- **Deletion** (constitution 1.1.0): the only DELETE path is `documents.delete_document`, which
  removes one document and every row derived from it in one transaction (the retained original and
  page-image cache are removed after commit). Database triggers refuse DELETE on every table unless
  a `deletion_guard` row exists, and only that function writes one, inside its transaction.
  `model_calls` is never deleted: the call log, its costs, and the response cache outlive documents.
- Timestamps are ISO-8601 UTC text.

## Entity–relationship overview

```text
Document 1─* ExtractionRecord
Document 1─* Page
Document 1─* BoundarySet (append-only) 1─* ReadingUnit (hierarchical via parent_id)
ReadingUnit 1─* Block 1─* SourceSentence
Block 1─* Chunk  (chunk = contiguous sentence range of one block)
Chunk *─* SourceSentence (via range)
SourceSentence/Block *─* Locator (page markers)
ReadingUnit 1─* PrereadVersion (append-only) ─ role notes per Chunk/Block, outline, background flags
Chunk 1─* RenderingVersion (append-only) 1─* RenderedSentence *─* SourceSentence (Alignment)
RenderingVersion 1─* TermOccurrence ─* GlossaryEntry
Document 1─* GlossaryEntry 1─* GlossaryEntryVersion (append-only)
Chunk 1─* BackgroundNote (append-only)
ModelCall (call log + content-addressed cache) ←─ Provenance of every AI output
```

## Entities

### Document *(immutable after import, except `title`)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| title | TEXT | Defaults to PDF metadata title or first line; user-editable (not source text) |
| kind | TEXT | `pdf` \| `text` |
| original_sha256 | TEXT UNIQUE | Hash of the PDF bytes or of the pasted text (NFC) |
| original_path | TEXT NULL | Retained copy under `originals\<sha256>.pdf`; pasted text is stored in `ExtractionRecord.raw_text` |
| page_numbering | TEXT | `labels` \| `inferred` \| `file_index` \| `none` (pasted text) |
| imported_at | TEXT | |
| profile_id | TEXT | Rendering profile chosen for this document (default `philosophy`) |

**Validation**: a PDF with no text layer is rejected before a Document row is committed (US3-5).
Re-importing an identical file opens the existing document.

### ExtractionRecord *(immutable; one per extraction run)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK Document | |
| extractor_version | TEXT | e.g. `philreader-extract 1.0.0 / pymupdf 1.26.x` |
| created_at | TEXT | |
| raw_text | TEXT NULL | Pasted text only |
| removed_elements | JSON | Running headers/footers and page numbers: `[{page_index, bbox, text, reason}]` |
| hyphenation_joins | JSON | `[{block_id, offset, original:"phenom-\nenology", joined:"phenomenology", rule}]` |
| warnings | JSON | e.g. `page_numbering_fallback`, `inferred_boundaries` |

### Page *(immutable; PDFs only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK | |
| file_index | INTEGER | 0-based PDF page index |
| printed_label | TEXT NULL | Book's page number when determinable (R3b) |
| width, height | REAL | Points; used for thumbnail layout |

Page images are rendered on demand and cached under `pages\` (regenerable, not in the database).

### BoundarySet *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK | |
| source | TEXT | `bookmarks` \| `headings` \| `user` \| `paste` |
| status | TEXT | `proposed` \| `confirmed` |
| boundaries | JSON | `[{block_start_id, title, level}]`, ordered |
| created_at | TEXT | |

Only the latest `confirmed` set defines the reading units. Confirming creates a new set (the proposal
is kept). **Rule**: no rendering request for a document is accepted until a confirmed set exists
(FR-003).

### ReadingUnit

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK | |
| boundary_set_id | FK | |
| parent_id | FK ReadingUnit NULL | Hierarchy (e.g., Part → Chapter); v1 renders leaf units |
| seq | INTEGER | Order within parent |
| title | TEXT | |
| text_sha256 | TEXT | Hash of the concatenated block texts (input fingerprint for pre-read and rendering) |

### Block *(immutable)*

A source paragraph, heading, or note.

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| reading_unit_id | FK | |
| seq | INTEGER | Source order within the unit; notes come after body blocks |
| kind | TEXT | `paragraph` \| `heading` \| `note` |
| text | TEXT | Exact extracted text after rejoining line-break hyphens; **never modified afterwards** |
| text_sha256 | TEXT | |
| word_count | INTEGER | |

### SourceSentence *(immutable)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| block_id | FK | |
| seq | INTEGER | Order within block |
| start, end | INTEGER | Offsets into `Block.text`; `text` is derived as `Block.text[start:end]` |
| label | TEXT | Stable prompt id, e.g. `s12.3` (block seq.sentence seq) |

**Validation**: the sentence spans of a block are contiguous and non-overlapping, and cover the block text apart from
whitespace between sentences (tested invariant).

### Locator *(immutable)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| block_id | FK | |
| offset | INTEGER | Code-point offset in the block where the locator begins |
| scheme | TEXT | `page` (v1); generic for future `verse`, `line`, … |
| page_id | FK Page NULL | For `scheme = page` |
| display | TEXT | e.g. `"134"` or `"xii"`, or `"[PDF p. 37]"` for the `file_index` fallback |

A paragraph that spans a page break carries a page Locator at the offset where the break occurs (US6-3).

### Chunk *(immutable structure; one mutable pointer)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| block_id | FK | |
| seq | INTEGER | Order within block |
| first_sentence_seq, last_sentence_seq | INTEGER | Contiguous range in the block (Principle III) |
| part_of_split | BOOLEAN | True when the block was split (> 250 words); drives the "same paragraph" cue |
| text_sha256 | TEXT | Hash of the chunk's source span |
| shown_version_id | FK RenderingVersion NULL | **Pointer**: which version is displayed |
| status | TEXT | `none` \| `pending` \| `streaming` \| `ready` \| `failed` (see state machine) |
| failure_reason | TEXT NULL | Plain-language reason for `failed` |

**Invariants**: the chunks of a block cover all of its sentences in order without gaps or overlaps. Chunks of
a reading unit are ordered by (block.seq, chunk.seq).

**Future manual split/merge (deferred, not built in v1)**: the model can support it without restructuring.
A later version would add an append-only `ChunkSet` per block (automatic in v1, user-defined later)
and point Chunk at its set. Renderings attach to chunk ids, so renderings of an earlier set stay
valid and viewable (Principle IV).

### PrereadVersion *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| reading_unit_id | FK | |
| outline | JSON | `[{heading, summary, block_labels[]}]` |
| role_notes | JSON | `{block_label: "Definition; sets up the account of despair"}` |
| background_flags | JSON | `{block_label: {topic}}`; only flagged blocks get a background marker |
| glossary_candidates | JSON | Raw proposals as returned (what was merged is recorded in GlossaryEntryVersion) |
| status | TEXT | `streaming` \| `ready` \| `failed` |
| provenance_call_id | FK ModelCall | |
| created_at | TEXT | |

Role notes are stored per block. A split block's chunks each show the block's note on the first row
and a "continued" cue on the rest.

### RenderingVersion *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| chunk_id | FK | |
| seq | INTEGER | 1, 2, 3… per chunk (version arrows) |
| author | TEXT | `ai` \| `user` |
| based_on_version_id | FK NULL | For user edits and single-sentence regenerations |
| request | JSON | `{kind: initial|regenerate|sentence|edit, preset?, hint?, variant?, sentence_id?}` |
| text | TEXT | Ordered concatenation of rendered sentences (separator: single space) |
| preread_version_id | FK | Pre-read context used |
| provenance_call_id | FK ModelCall NULL | NULL for user edits |
| validated_at | TEXT | Rows exist **only** after validation passes (R10) |
| created_at | TEXT | |

### RenderedSentence *(immutable)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| rendering_version_id | FK | |
| seq | INTEGER | Display order (may differ from source order within the chunk) |
| text | TEXT | |
| author | TEXT | `ai` \| `user` (a user edit can change one sentence; others are copied with their author kept) |

### Alignment *(immutable)*

| Field | Type | Notes |
|---|---|---|
| rendered_sentence_id | FK | |
| source_sentence_id | FK | Must belong to the same chunk |
| PK | (rendered_sentence_id, source_sentence_id) | Many-to-many |

**Validation (FR-014; enforced before insert, R10)**: each rendered sentence has ≥ 1 alignment; every
source sentence in the chunk has ≥ 1 alignment; no alignment points outside the chunk.

### GlossaryEntry *(identity)* and GlossaryEntryVersion *(append-only)*

GlossaryEntry:

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| document_id | FK | One glossary per document (FR-018) |
| key | TEXT | NFC-casefolded canonical term; UNIQUE (document_id, key) |
| created_at | TEXT | |

GlossaryEntryVersion:

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| entry_id | FK | |
| seq | INTEGER | |
| term | TEXT | Display form, e.g. *Dasein* |
| surface_forms | JSON | Source spellings and inflections to match, e.g. `["Dasein", "Dasein's"]` |
| rendered_as | TEXT | Form used in renderings (default = term) |
| gloss | TEXT | |
| origin | TEXT | `ai` \| `user` |
| state | TEXT | `active` \| `removed` (removal is a tombstone version) |
| source_call_id | FK ModelCall NULL | For `ai` origin |
| created_at | TEXT | |

**Precedence rules (FR-019, Principle V)**:

1. The current version is the highest `seq`.
2. An automatic process (pre-read merge) may add a version **only** when the current version has
   `origin = ai` or the entry does not exist. If the current version has `origin = user`, AI candidates for that key are
   recorded in `PrereadVersion.glossary_candidates` only and never applied.
3. A user `removed` tombstone also blocks automatic re-adding of the key.
4. Only versions with `state = active` are supplied to rendering.

### TermOccurrence *(immutable)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| rendering_version_id | FK | |
| entry_id | FK GlossaryEntry | |
| entry_version_id | FK GlossaryEntryVersion | Version used for this rendering |
| rendered_sentence_id | FK | |
| r_start, r_end | INTEGER | Offsets in rendered sentence text (dotted underline) |
| source_sentence_id | FK | Must be aligned to the rendered sentence |
| s_start, s_end | INTEGER | Offsets in `Block.text`: the **exact source string** (FR-016) |

Occurrences of an entry across the document (the panel's "where it occurs") are a query over
TermOccurrence joined to each chunk's shown version, plus a deterministic surface-form scan of
source sentences.

### BackgroundNote *(append-only)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| chunk_id | FK NULL / entry_id FK NULL | Attached to a chunk or a term |
| topic | TEXT | From the pre-read flag |
| text | TEXT | Shown only in the side panel, labeled "AI-generated background" |
| provenance_call_id | FK ModelCall | |
| created_at | TEXT | |

### ModelCall *(append-only; call log + content-addressed cache)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| request_hash | TEXT INDEX | R11 canonical hash |
| purpose | TEXT | `preread` \| `render` \| `render_repair` \| `render_sentence` \| `background` \| `eval_render` \| `eval_judge` \| `eval_seed` |
| model_family | TEXT | From the profile, e.g. `opus` (or `pinned`) |
| model_resolved | TEXT | Concrete id sent in the request, e.g. `claude-opus-5-5` (research R8a) |
| model_served | TEXT | From the response (differs when a refusal fallback served it) |
| prompt_id, prompt_version | TEXT | |
| profile_id, profile_version | TEXT | |
| params | JSON | effort, max_tokens, fallbacks setting, preset, hint, variant |
| input_hashes | JSON | `{reading_unit_text, chunk_text, preread_version, glossary_entry_versions[], preceding_blocks[]}` |
| response | JSON NULL | Raw structured output (for cache replay) |
| stop_reason | TEXT | |
| usage | JSON | input, output, cache_creation, cache_read tokens |
| est_cost_usd | REAL | From `pricing.toml` at call time |
| status | TEXT | `ok` \| `error` \| `refused` \| `invalid` (failed validation) |
| error | TEXT NULL | Scrubbed message |
| started_at, finished_at | TEXT | |

**Cache rule (FR-035)**: before a request, look up `request_hash` with `status = ok`. On a hit, reuse
the response and insert no new paid call (a zero-cost `cache_hit` log row records the reuse). The
**provenance** of every AI output (FR-017, Principle III) is the linked ModelCall row.

`render_repair` means *output repair*: one retry after the model returned output that failed schema or
alignment validation. It is unrelated to the constitution's "repaired source" layer (Principle II),
which corrects damaged extracted text and will be a separate entity.

### RenderJob

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| reading_unit_id | FK | |
| estimate | JSON | Shown estimate (range, chunks, cached chunks) |
| confirmed_at | TEXT | Required for multi-chunk jobs (FR-034) |
| status | TEXT | `running` \| `paused` \| `done` \| `interrupted` |

### SelfCheck *(append-only; optional SC-007 self-check, research R15.5)*

| Field | Type | Notes |
|---|---|---|
| id | TEXT PK | |
| chunk_id | FK | |
| rendering_version_id | FK | Version that was revealed |
| before | TEXT | `yes` \| `partly` \| `no` (answered before reveal) |
| after | TEXT NULL | Same scale, answered after reveal |
| created_at | TEXT | |

Recorded only when the self-check setting is on. Stays local and is never sent anywhere.

### Setting

Key/value store for reader preferences: font size, theme, overlay toggles (term underlines,
hover highlight, background markers, role notes), view mode, focus mode, last position, and the
token-ratio calibration (R12).

## Chunk status state machine

```text
none ──render requested──▶ pending ──first token──▶ streaming ──validated──▶ ready
  ▲                          │  ▲                       │
  │                          │  └──────retry────────────┤ validation failed twice /
  │                          ▼                          ▼ refusal / error
  └───────────────────── (app restart: pending|streaming → pending, offered for resume)
                                                        failed ──retry──▶ pending
ready ──regenerate / sentence regenerate──▶ pending (shown version stays visible until new one is ready)
ready ──user edit saved──▶ ready (new user-authored version becomes shown)
```

## Requirement traceability

| Requirement | Where it lives |
|---|---|
| FR-002 immutable source | Document/Block/SourceSentence immutable; ExtractionRecord + retained original |
| FR-004 exact strings and positions | SourceSentence offsets into Block.text |
| FR-005 chunking | Chunk ranges, `part_of_split` |
| FR-006 pages | Page.printed_label, Locator, Document.page_numbering |
| FR-007 pre-read | PrereadVersion |
| FR-014 alignment | Alignment + validator invariants |
| FR-016 term traceability | TermOccurrence with source offsets |
| FR-017 provenance | ModelCall linked from every AI output |
| FR-018/019 glossary | GlossaryEntry + append-only versions + precedence rules |
| FR-030 versions | RenderingVersion append-only, Chunk.shown_version_id pointer |
| FR-035 cache and log | ModelCall.request_hash, usage, est_cost_usd |
