# Research: Detect Damaged Text Layers and Repair Source Text Visibly

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

This feature extends feature 001. Its tech stack is fixed by [001 plan](../001-side-by-side-reader/plan.md)
(Python 3.13, FastAPI, SQLite, PyMuPDF, vanilla JS), so there are no stack unknowns. The unknowns
below are design questions. Numbers marked *initial* are starting values to be calibrated against the fixtures
so the spec's success criteria can be met; they are not final.

## What already exists (audit of the code on this branch)

| Spec need | Already in 001 | Gap this feature closes |
|---|---|---|
| Running headers/footers, page numbers, margin numbers, OCR specks removed and recorded | `ingest/cleanup.py` (`classify_running`, `margin_number`, `ocr_noise`), `ExtractionRecord.removed_elements` | Marginal numbers ("H. 54") are dropped, not kept as locators (R7) |
| Footnotes as separate `note` blocks | `ingest/cleanup.py` (`split_footnotes`) | Markers fused into body words ("demonstration1", "kind.t", "Dasein2") stay in the text, with no link to the note (R4) |
| Paragraphs joined across page breaks; page breaks kept as locators | `Block.page_breaks`, `locators.py` | The reading view draws a **visible inline marker in the text** at the break (`static/js/pages.js`, "inline marker at the exact offset"), which is what appears spliced into sentences, as in "mean PDF p. 2a spatial" (R5) |
| Printed page numbers | `ingest/pagelabels.py` (labels, then inference from running elements, then file index) | Inference fails on OCR scans where the folio is misread, so locators show the file index (R7) |
| Immutable source, append-only derived data | Immutable `blocks`, `source_sentences`; delete-guard triggers | No layer between source and rendering for corrections (R2, R3) |
| Rendering from source text | `render/prompts.py` builds requests from block text | Must build from effective text, and the instructions must forbid silent repair (R9) |

## R1. Text-quality scoring (deterministic, no model, free)

- **Decision**: score every logical page with local signals only, then classify the document.
  Signals per page, each a rate over word tokens:
  1. **Unknown-word rate**: tokens not in a bundled English word list and not "recurring" (see below).
  2. **Mixed-case-inside-word** ("wiH"), **digit-inside-word or leading digit before a lowercase word**
     ("1 myself"), and **stray symbols inside words** (`~`, `?`, `|` between letters).
  3. **Run-together tokens**: a lowercase token of 16+ letters with no hyphen that splits into two or
     more known words ("itselfunderstandingly").
  4. **Speck lines**: lines of one or two punctuation characters (already tracked as `ocr_noise`).
  A token is "recurring" (assumed to be a genuine coinage or foreign word) when it appears 3 or more
  times in the document or is in the glossary; this is what keeps "colo", "diligo", and coinages from
  scoring as damage.
- **Page score** is a weighted bad-token rate. *Initial* page verdicts: clean under 2%, damaged 2–25%,
  unusable over 25%. Document verdict: **unusable** if more than 40% of pages are unusable or fewer
  than 20 characters per page on over 80% of pages (the existing no-text check); **damaged** if more
  than 5% of pages are damaged or any page is unusable; otherwise **clean**.
- **Word list**: a vendored plain-text list built from public-domain English texts (provenance recorded
  in the repo; no network at runtime; Principle VI). Not genre-specific.
- **Output**: `QualityReport` with per-page score, verdict, top reasons ("14 unknown words, 3 run-together
  tokens"), and the 10 worst pages. Report text avoids implying that unknown words are certainly wrong.
- **Calibration**: thresholds are tuned on the fixture set to meet SC-003 (≥ 95% of pages correctly
  classified). Tests are written first with labeled clean and damaged pages.
- **Rationale**: scoring on import must be instant and free (spec FR-001a: existing documents are scored
  on open with no model call). A model is only for repair.
- **Alternatives rejected**: a model-based quality check (costs money on every import and violates
  FR-001a); character n-gram language model (heavier, harder to explain to the reader); OCR confidence
  values from the PDF (not present in most text layers).

## R2. Where the repaired source lives: a layer of recorded corrections over immutable blocks

- **Decision**: `Block.text` and `SourceSentence` stay exactly as extracted (Principle II). Repair adds
  **corrections**, each pointing at an offset range of one block's original text. The **effective text**
  of a block is the original with every correction in force applied. It is computed on read, never stored
  as a replacement for the original, and comes with an **offset map** (effective ↔ original) built from
  the same corrections.
- **Sentence structure is fixed.** Sentence spans, labels, and chunk membership come from the original
  segmentation and do not change when text is repaired. A correction must lie inside one sentence. A
  fix that would cross a sentence boundary is not applied and is recorded as an uncertain span.
  Consequences: alignments, chunk structure, sentence labels, and `Locator` offsets stay valid;
  only offsets *into* text need mapping.
- **Rationale**: this keeps the 001 data model (chunks, alignments, locators) working unchanged and makes
  "original extraction viewable" trivial (just do not apply the corrections).
- **Alternatives rejected**:
  - *Store a full repaired copy of each block and re-segment it*: new sentence ids would orphan
    alignments, term occurrences, and every existing rendering.
  - *Mutate `Block.text`*: forbidden by Principle II.

## R3. Corrections are append-only, with decisions kept separately

- **Decision**: three append-only tables ([data-model.md](data-model.md)):
  `repair_runs` (one per pass), `corrections` (one per proposed change or uncertain span), and
  `correction_decisions` (every accept/reject/edit by the reader, newest wins).
- **Status** is derived: *applied* if no decision exists and the correction is a confident fix;
  otherwise the newest decision (*accepted*, *rejected*, *edited*). Uncertain spans are never in force
  unless a decision supplies a replacement.
- **Identity**: a correction is identified by `(block_id, orig_start, orig_end)` in original-text
  offsets, which never change. A later pass that proposes a change for an already-decided span is
  discarded (FR-018: the reader's decisions are never overwritten). For an undecided span, the later
  proposal is appended and supersedes the earlier one.
- **Rationale**: Principle IV (nothing derived is destroyed), and the status model matches the
  clarified spec (confident corrections apply immediately and are reversible).

## R4. Footnote markers fused to words

- **Decision**: separate fused markers **during extraction** (deterministic, free, reproducible) and
  record every separation in the extraction record, as hyphenation joins already are. This is a new
  extractor version (1.2.0).
- **Rule**: inside a body block, a candidate marker is a trailing digit run (1–3 digits), `*`, `†`, `‡`,
  or one of a small set of OCR look-alikes (`t`, `i`, `ii`, `iii`, `l`) **attached** to a word or
  to terminal punctuation. It is accepted as a marker only if the same page (logical page) has a footnote
  block whose leading marker matches it. This rule is what protects real words ("Dasein2" is a marker;
  "kind.t" is a marker only if a note starts with `t`; "tit", "ii" as a word are never touched).
  Roman look-alikes require an exact match to a note's marker on that page.
- **Storage**: the marker is removed from the body text, and a `footnote_refs` row records
  `(block_id, offset, marker, note_block_id)`, plus the original surface in the extraction record
  (`footnote_markers`: `{page_index, block_seq, offset, original: "Dasein2", marker: "2"}`). The UI draws the
  marker as a superscript link from the ref, not from the text.
- **Edge cases**: digits that belong to the text ("section 12", "1927") are not touched because they are not
  attached to a word with no space or do not match a note on the page; ambiguous matches are left in the
  text and counted as "unlinked markers" in the quality report (SC-002 requires ≥ 95% separated and linked).
- **Alternatives rejected**: doing this as a repair correction (it needs no model; making it a
  correction would also cost a decision per marker); an AI pass (cost, nondeterminism).

## R5. Page markers must never be text

- **Finding**: the stored text has no page marker. `static/js/pages.js` inserts an **inline marker element
  at the page-break offset** inside the paragraph, and that is what a reader sees spliced into a sentence
  (and what copy-and-paste picks up).
- **Decision**: stop drawing inline markers inside the text flow. The page break is shown as a thin marker
  in the **margin**, aligned to the line containing the offset (the margin column already holds the page
  marker for the row's start). The marker is a non-text element: not selectable, not copied, and excluded
  from the sentence-hover mapping. Keyboard users reach it as a margin item.
- **Test**: a UI test asserts that for every row, the source cell's text content equals the effective
  block text (no marker characters), including for a paragraph with a mid-sentence page break
  (SC-001, zero page markers in body text).
- **Also check**: the same marker string must not be sent to the model. `render/prompts.py` does not add
  locators today; a unit test locks that in.

## R6. Repair pass (the only model call in this feature)

- **Request shape**: one request per **repair group**: consecutive damaged pages' blocks, up to about 1,500
  words, with sentence labels. The text sent is the effective text with no other context except the
  document title and glossary terms (to protect coinages). **No page images** are sent (FR-012a,
  Principle VI).
- **Output** (structured, [repair-output.schema.json](contracts/repair-output.schema.json)): a list of
  proposals, each `{sentence_label, original, replacement, kind, confidence, note}`, where `kind` is one of
  `misread`, `run_together`, `split_word`, `stray_symbol`, and `confidence` is `confident` or
  `uncertain`. For an uncertain span the model may give a `suggestion`, which is shown to the reader
  but never applied.
- **Offsets are computed by the app, not the model.** The app locates `original` inside the named sentence.
  The proposal is accepted only if the substring occurs **exactly once**; otherwise it needs the optional
  `occurrence` index, and failing that it is recorded as uncertain.
- **Deterministic validator** (test-first, runs before anything is stored):
  1. `original` found exactly once in that sentence; correction does not cross a sentence boundary.
  2. **Protected tokens are never changed**: anything in brackets (`[In-sein]`), tokens containing
     non-Latin script (Greek), hyphenated coinages (letters joined by hyphens, 2+ hyphens or a
     capital-after-hyphen pattern), glossary terms and approved forms, and **recurring tokens**
     (the same R1 definition). A proposal touching one is dropped and, if the model was confident,
     recorded as uncertain with the note "looked foreign or technical".
  3. **Edit-size bound**: a confident `misread` or `stray_symbol` fix must be within edit distance
     ≤ 2 characters or ≤ 40% of the word (whichever is larger) so it cannot swap in a different word;
     `run_together` replacements must differ from the original only by inserted spaces; `split_word`
     only by removed spaces.
  4. **Page budget**: if the accepted proposals change more than the configured share of a page's words
     (*initial* 15%, setting `repair.max_page_change`), the page's proposals are not applied; every one
     is stored as an uncertain span and the page is flagged "needs manual review" (FR-012).
  5. Replacement is plain text (no markup); nothing the model returns is rendered as markup.
- **Failure handling**: one repair retry for a malformed response (same pattern as the 001 validator and
  `render_repair`; here it is *output* repair); on a second failure the group is marked failed with a plain
  reason and nothing is applied. Other groups continue.
- **Model**: new `[repair]` table in `profiles/philosophy/profile.toml` (family default `sonnet`;
  OCR repair is shorter-context and benefits from a stronger model, while the cost stays small because only
  damaged pages are sent). Estimated with the existing cost module and `pricing.toml`; real figures come from
  the first live eval, not from this document.
- **Prompt**: `profiles/philosophy/prompts/repair.md` with front-matter version (Principle X). Its rules:
  fix only clear OCR/typesetting damage; never normalize spelling, archaisms, hyphenation style,
  capitalization, or translation choices; leave foreign words, bracketed words, Greek, and coinages alone;
  when unsure, report uncertain with a suggestion instead of fixing.
- **Cost gate**: reuse the 001 estimate/confirm pattern (`estimate_id`, local estimate with range).
  Identical groups hit the content-addressed cache (`request_hash`) and are not paid twice. A new
  `purpose = 'repair'` is logged in `model_calls`.
- **Alternatives rejected**: vision/page-image repair (Principle VI, cost; spec clarified text-only);
  letting the model return offsets (models miscount code points); one request per page (more overhead,
  less context across a page break).

## R7. Printed page numbers and marginal pagination

- **Printed numbers**: keep R3b of 001 (labels → inference → file index), and make inference tolerant of OCR
  damage: normalize folio strings before matching (strip spaces/punctuation, map `l`/`I`/`|`→`1`, `O`→`0`,
  `S`→`5`, roman look-alikes), accept a mapping when at least 5 pages in a window of 8 agree on a constant
  offset (instead of 5 consecutive), then fill gaps by offset. The labeled fallback stays "PDF p. N".
- **Marginal pagination** ("H. 54" for Heidegger's German pagination): the extraction already identifies
  lone numbers in the outer margin as `margin_number`. Keep them: store each as a locator with
  `scheme = margin` in a new `margin_locators` table (the existing `locators.scheme` CHECK does not
  allow a new scheme and rebuilding that table is not worth it). The display text comes from the page's
  margin text including a short prefix when present ("H." + number). The marker shows in the margin
  at the line where it sits and never in body text.
- **Measure**: SC-006 (≥ 95% of paragraphs show a printed page) is computed per document in the quality
  report: paragraphs with a printed page ÷ paragraphs, so the reader can see it.

## R8. How rendering and chunking see the repaired text

- **Decision**: the render pipeline asks one function, `effective_chunk_text(chunk_id)`, for its input.
  The chunk's `text_sha256` (hash of the original span) is unchanged. Each new `RenderingVersion` records
  `source_text_sha256` = hash of the effective chunk text **at render time**.
- **Stale is derived, not flagged**: a rendering is stale when the current effective chunk text hash differs
  from its recorded `source_text_sha256` (rows made before this feature have NULL and are compared with the
  original `text_sha256`). Accepting an applied correction changes no text, so nothing becomes stale;
  rejecting or editing one does; finishing a repair pass does for chunks it changed. This makes FR-017
  exact and needs no bulk updates (and no UPDATE on append-only tables).
- **Cache key**: `request_hash` already hashes the prompt input text, so effective text yields a different
  key automatically; unchanged chunks keep hitting the cache.
- **Offsets in old renderings**: `term_occurrences` hold source offsets into the effective text **at
  render time**. When a rendering is stale those offsets can no longer be trusted: the view keeps sentence-level hover
  (sentence ids never change, R2) and hides term-occurrence highlights for stale renderings until they are
  regenerated. When the rendering is current, offsets apply to the current effective text.
- **Uncertain source flag**: derived at read time. A rendering shows "covers uncertain source" when its chunk
  contains an uncertain span with no decision (FR-016a). A decision that supplies text stales the rendering by
  the rule above; "leave as is" clears the flag and changes no text, so it does not stale.

## R9. Rendering must not repair text without a recorded, marked reading

- **Amended (owner's decision, 003 R12)**: paragraph renderings (`render.md`) may read clearly damaged text as intended if each reading is reported for recording and marking by 003; `render_sentence.md` keeps "as written" until 003 changes it. Stored text is unchanged and repair-pass corrections apply first. Until 003 builds the recording, `render.md` carries the rule below.
- **Decision**: add a rule to `profiles/philosophy/prompts/render.md` (and `render_sentence.md`):
  "The source may contain extraction damage. Render it as written. Do not correct spelling, repair
  words, or guess a damaged word; if a passage is unintelligible, restate only what is intelligible and keep
  the damaged words quoted." This changes a prompt, so the profile version is bumped and the evaluation
  set is run with results committed (Principle X). The 001 eval set is clean text, so a small damaged-text
  case set is added (R10).
- **Unit test**: given a chunk whose effective text still contains a flagged uncertain span, the built
  request contains the span verbatim (no silent substitution).

## R10. Evaluation and test data (public domain only; Principle VI)

- **Synthetic damage with known answers**: a generator takes public-domain passages (already under
  `tests/fixtures/texts/`) and applies seeded OCR-style damage: letter confusions (`m→rn`, `h→li`, `l→1`,
  `I→l`), case flips inside words (`will→wiH`), run-together words, fused footnote markers, spliced page
  markers, stray symbols. It writes the damaged text and an answer key `{original span → correct}` plus a
  list of **protected** items (bracketed foreign words, Greek, coinages) that must stay unchanged.
- **Repair eval** (`uv run philreader eval --source-repair`, live, separate from the default test run per
  Principle XI): measures the word-level OCR errors fixed (SC-004 ≥ 98%) and correct words changed
  (SC-004 < 0.5%), per damage type, and writes results to `eval/results/` with the prompt/profile version.
- **Quality-score and structure tests (offline, default run)**: labeled clean and damaged page sets for
  SC-003; marker separation and linking for SC-002; page-marker and printed-page tests for SC-001 and SC-006.
- **Local copyrighted sample**: the user's own Being and Time scan and a hand-corrected sample stay in
  `tests/fixtures/local/` (git-ignored). A local-only test runs if the folder exists, and is skipped
  otherwise. Nothing from it is committed (FR-022).

## R11. Interface changes (summary; details in contracts)

- **API**: quality report, repair estimate and job, list/decide corrections, accept all on a page,
  `effective` text and marks in the unit view ([contracts/http-api.md](contracts/http-api.md)).
- **UI**: quiet marks for corrected and uncertain spans; hover/focus shows the original; `o` toggles the
  original extraction; `5` toggles correction marks (the existing overlays use `1`–`4`); `]` / `[` jump
  to the next/previous mark; a dismissible, non-modal banner for damaged documents; and a per-page review
  panel in the side panel ([contracts/ui-repair-view.md](contracts/ui-repair-view.md)). Per-row controls
  follow the amended Principle XII (shown on hover or focus).
- **Low user effort** (clarification): nothing blocks reading. The banner is dismissible, the review panel
  is optional, repair is one action for all damaged pages, and all confident corrections apply at once.

## R12. Migrating existing documents

- **Scoring**: runs on open from `extracted_blocks`/`blocks` already in the database (no model call, no
  cost), stored as a new `quality_reports` row (FR-001a).
- **Structural re-extraction**: footnote-marker separation (R4) needs a new extractor version. The
  existing re-extract path (`ReextractResult`) is reused, offered as a one-click "Update text structure"
  action when `extractor_version` is older than 1.2.0. Because that path rebuilds blocks, existing
  renderings are kept and shown as made from the older extraction (Principle IV); the action says so
  before running. How block ids are carried across a re-extraction is checked against the current
  `pdf_import.py` behavior during tasks, and the tasks include a test that no rendering is lost.
- **Deletion**: the new tables are added to the document-deletion path and get delete-guard triggers
  (migration pattern from `0003`). `model_calls` still survives deletion.
