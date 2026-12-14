# Research: Enforce Rendering Quality

## R1. Overlap measure

- **Decision** (owner-specified): share of the rendering's word trigrams that appear in the source **paragraph**
  (effective text of the whole block, even when the row is part of it). Lowercased, punctuation stripped, each
  protected term collapsed to a single token. Reject when above **0.70**, setting `checks_overlap_threshold`,
  range 0.20–0.95.
- **Waiver** (no overlap test, reason stored): fewer than 12 unprotected source words ("very short passage"), or
  protected and quoted words are at least half the source ("mostly protected terms and quotations").
- **Rationale**: containment of the rendering in the source is what "near-copy" means; trigrams survive small
  word swaps without matching common pairs. 0.70 rejects near-copies; SC-003 (median ≤ 0.40) is measured
  separately and is stricter.
- **Alternatives**: edit distance (punishes reordering unevenly, hard to explain); embeddings (a new dependency
  or a paid call); ROUGE library (a dependency for a few lines).
- **Note**: the live §12 run shows whether 0.70 catches the observed copyedits.

## R2. Glosses and where their text comes from

- **Decision**: glossary terms take the gloss already in the glossary, placed with the existing `terms`
  occurrences. Foreign words not in the glossary take a gloss from a new `glosses` output array. The app shows
  only the first per paragraph, across the paragraph's rows.
- **Rationale**: Principle V requires one consistent gloss per term, and placement data already exists. Old
  renderings get term glosses with no re-render.
- **Check**: every row whose source contains the word must keep it and have a gloss attached to it, so rows
  render independently; "first occurrence per paragraph" is a display rule. An entry with an empty gloss needs no
  gloss (a retry could not supply one) and is listed in the check results. Nothing is looked for in the
  rendering text itself (no parentheticals).
- **Alternatives**: model writes every gloss (inconsistent, more output tokens); parenthetical or appositive
  glosses in the rendering text, found by a window check (rejected by the owner).

## R3. Special-sense words

- **Decision** (clarified): glossary entries gain `kind` = `term` | `special_sense` | `foreign`. For a
  `special_sense` entry the model either lists an occurrence under `terms` or names the entry in
  `ordinary_sense`. Silence is a missing gloss. A declared ordinary sense also lifts the verbatim requirement.
- **Where kinds come from**: the pre-read proposes them (`preread.md` and its schema gain `kind`); the reader can
  change them. Existing entries are `term`.

## R4. Term violations

- **Decision**: compare each rendered sentence with the source sentences it covers, using alignment.
  1. A protected source form is missing from every sentence aligned to it.
  2. A form appears with different capitalization than any aligned source form (a sentence-initial capital on a
     lowercase source word is allowed).
  3. A rendered sentence uses a form from one side of a confusable group while its aligned source has only the
     other side.
- **Protected**: glossary `rendered_as` forms, hyphenated coinages (three or more parts, or a capitalized part,
  or a glossary form), capitalized terms (capitalized away from a sentence start, not `I`), foreign words.
- **Confusables**: `profiles/philosophy/confusables.yaml`, a list of pairs, each side a list of forms, with
  `case_sensitive: true` for Being/being. Plus each entry's `confusable_with`.

  ```yaml
  - {a: [phenomenal, phenomenally], b: [phenomenological, phenomenologically]}
  - {a: [Being], b: [being], case_sensitive: true}
  ```

  Shipped pairs: phenomenal↔phenomenological, ontical↔ontological, existential↔existentiell,
  categorial↔categorical, Being↔being, primordial↔original.
- **Rationale**: per-sentence comparison catches "Being" → "being" even when the passage uses both.
- **Alternatives**: whole-chunk presence (misses partial swaps); a judge call per rendering (cost on every row).

## R5. Retry flow

- **Decision**: after the alignment validator accepts a version, run the checks. On failure, store that version,
  send **one** feedback request for the failing rows only (prior output, then feedback from
  `render_feedback.md`), and check the result. Show the retry if it passes alignment, flagged if it still fails a
  check; otherwise show the first, flagged. If the call fails, show the first, flagged "unverified".
- A row's check results are written once, when its outcome is decided. The row is not marked ready before that.
- The existing alignment repair is separate and unchanged, so a row can cost at most three calls.
- **Sentence regeneration** retries only when the failure comes from the new sentences; otherwise it flags.
- **Cache**: the retry's messages differ from the first request's, so its hash differs and it can never replay
  the failed output. Identical retries are served from the cache like any call.
- **Logging**: purpose `render_repair`, `prompt_id` `render_feedback` (no `model_calls` change).
- The request lists every failed check. After the one retry the result is stored and flagged.

## R6. Stored renderings and bulk re-render

- **Decision**: on unit load, check any shown version that has no result for the current checker version and is
  not stale. The offered re-render sends the R5 feedback request against the stored version, so it is one call
  per row. Left out: reader-edited versions, versions that are already a retry or have one, stale rows.
- **Rationale**: a plain re-render with unchanged inputs would be a cache hit returning the same failing text.

## R7. Estimates

- **Decision**: each render request gets a retry allowance: the prefix read from cache, the volatile block, the
  prior output, and the feedback. `mid` adds 50% of it, `high` adds all of it. Single-row regeneration and the
  bulk offer include it too.

## R8. Keeping the instructions separate

- **Decision**: `render_philosophy.md` (owner's, plan "`render_philosophy.md`") defines the rendering. `render_output.md` (which gloss
  fields to fill) is appended after it and after `render_sentence.md`. Both versions go in `input_hashes`
  (`instructions_version`, `output_contract`), and both are in the request hash as system text.
- `render_sentence.md` replaces its "render as written" rule with the reported-reading rule (R12).
- Synthetic recordings are re-keyed with `uv run python -m tests.fixtures.rehash`.

## R9. Evaluation

- **Decision**: `uv run philreader eval --rendering [--case PATH]` loads YAML cases (`*.yaml`, `safe_load`, then
  validated against `eval-case.schema.json`) from `eval/rendering_cases/` and `tests/fixtures/local/eval/`, renders them, and scores: required terms, required glosses, forbidden
  substitutions, overlap, and length ratio deterministically; must-preserve claims with the two existing judge
  families (a claim is kept only if both say so).
- Scores are given per paragraph and overall, including the median overlap (SC-003). A case's glossary entries are
  added as the reader's own, so they count as locked (SC-006).
- It grades the **shown** version. The existing `eval` command also changes to grade the shown version, since the
  first AI version may now be a rejected attempt. It also gives the judges the effective text.
- The `eval` command also gains the damaged-text cases 002 T057 names (`eval/damaged/`): a damaged word changed
  without a recorded reading or correction fails (002 SC-007).
- 002 deferred the full evaluation until after this feature: one run covers both, and this feature is not merged
  before it.
- Results go to `eval/results/rendering/` (so 001's "previous result" lookup does not pick them up), with ids and
  numbers only. The report has one score block per case.
- "The full evaluation set" in SC-005/SC-006 means every case file present.

## R10. Foreign-word detection

- **Candidates** (owner-specified three, plus what was already there): bracketed spans; italic phrases from the
  PDF; words not in the English list (capitalized mid-sentence words are skipped unless bracketed or italic);
  non-Latin script; glossary entries of kind `foreign`. Spans of more than five words and all-digit spans are
  ignored.
- **The model decides the doubtful ones**: candidates are listed in the request. For each, the model returns a
  gloss or names it in `not_foreign`. Glossary foreign words cannot be declared away. Silence is a missing
  gloss. This is the same pattern as R3.
- **Word list**: vendored `glossary/english_words.txt` built from SCOWL (permissive licence, US and British
  spellings, inflected forms). 002's `ingest/wordlist.txt` (about 6,400 words, a page-scoring aid) is far too
  small for this.
- **Alternatives**: trusting all three detectors outright (every emphasis italic would demand a gloss and force a
  retry); filtering brackets and italics by the word list (would miss foreign words spelled like English ones,
  such as "in" or "an").

## R11. Italic phrases

- **Decision**: the extractor records, per extracted block, the italic phrases (PyMuPDF span flag bit 2, or a
  font name containing "Italic" or "Oblique") as a list of strings, extractor 1.4.0 (1.3.0 is already in use).
  Detection looks for each phrase in the block's effective text.
- **Re-extraction**: italics join the comparison that decides whether anything changed (today kind, text, and
  page), or a PDF whose only difference is italics would be reported unchanged.
- **Rationale**: phrases survive hyphenation joins, footnote-marker removal, and corrections; character offsets
  would need mapping through all three.

## R12. Readings of damaged text (owner's decision)

- **Decision**: a paragraph or single-sentence rendering may read clearly damaged text as intended, and must
  report each such reading in `readings`. The app marks it. Unclear text stays `[unclear]`. Regenerating one
  sentence keeps the recorded readings of the sentences it leaves untouched.
- **Check**: a reading that cannot be placed (its `source` is not in the source sentence, or its rendered span
  does not resolve) is dropped. So is nothing else silently: a dropped reading, and a source word that looks damaged
  and is neither kept nor reported, are both listed under `unreported_reading`, retried once, and flagged
  `unmarked_reading`. "Looks damaged" means a digit or stray symbol inside the word, or a word not in the word
  list that is no glossary form or foreign-word candidate. A footnote marker stuck to the end of a kept word is not
  damage. Detection is partial: a misreading that is itself a real word is not caught.
- **002**: its FR-016 allows this ("never without a recorded, marked reading"), for single sentences too since
  the owner's later decision. Corrections from 002's repair pass apply first; readings cover only damage left in
  the effective text.
- **Matching**: `source` strings are matched against the effective text the model was sent, as term quotes are
  since `9881f5a`.
- **Constitution**: Principle II forbids *implicit* repair; a marked reading is explicit and the source is
  unchanged.

## R13. Ambiguity notes (owner's decision)

- **Decision**: returned in `ambiguities` under the three conditions of FR-022, drawn beside the words like a
  gloss. Not checked automatically. A note is about the source's wording, never a competing interpretation.
- Each request is independent: a note on one paragraph is not passed to later requests.

## R14. Windows and offline

- Checks are pure Python over strings; nothing platform-specific. The default test run stays offline.
