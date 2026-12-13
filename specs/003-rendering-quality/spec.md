# Feature Specification: Enforce Rendering Quality

**Feature Branch**: `003-rendering-quality` (spec directory; no branch hook is configured)

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Enforce rendering quality: genuine plain-English renderings with glosses and no silent term changes. Testing on Being and Time §12 showed renderings nearly identical to the source (copyedits, not plain English), with no glosses for technical terms ('existentiale', 'categorial', 'ontical', 'present-at-hand', 'facticity', 'primordial'), untranslated foreign words ('colo', 'habito', 'diligo', 'innan', 'bei'), and silent substitutions that change meaning ('phenomenal' → 'phenomenological' twice, 'Being-present-at-hand' → 'being present-at-hand', 'primordially' → 'originally')."

## Terminology used in this spec

- **Check**: an automatic test run on a rendering after it is produced: source overlap, glosses, term protection, length ratio.
- **Overlap**: the share of a rendering's word sequences that also appear in its source passage.
- **Gloss**: a short in-rendering explanation of a term or foreign word, placed at its first occurrence in that paragraph's rendering.
- **Protected term**: a glossary term (accepted or locked), an approved surface form, a capitalized term of art, or a hyphenated coinage, which must appear unchanged.
- **Neighboring term**: a different word easily confused with a protected term (phenomenal/phenomenological, ontical/ontological, existential/existentiell, Being/being, primordial/original).
- **Flagged rendering**: a rendering that failed a check after its one retry; it is shown with a visible flag, never as a normal rendering.
- **Rendering instructions**: the hand-authored instructions the model follows. Their content is the owner's and is replaced separately; this feature does not write them.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reject near-copies (Priority: P1)

A rendering that mostly repeats its source's word sequences is not accepted as a plain-English rendering. It is retried once with feedback saying it was too close to the source. If the retry is still too close, it is shown with a "too close to source" flag and never as a normal rendering.

**Why this priority**: A near-copy defeats the product's purpose. Today these pass unnoticed.

**Independent Test**: Feed in a rendering that is a light copyedit of its source; verify one retry with feedback, then the flag if it is still too close. Feed in a genuinely reworded rendering; verify it passes.

**Acceptance Scenarios**:

1. **Given** a rendering whose overlap with its source exceeds the configured threshold, **When** it is checked, **Then** it is retried once with feedback naming the problem.
2. **Given** the retry is below the threshold, **When** it is checked, **Then** it is shown as a normal rendering and the first attempt is kept in history.
3. **Given** the retry is still above the threshold, **When** it is checked, **Then** it is shown with a "too close to source" flag and is never presented as clean.
4. **Given** the reader changes the threshold, **When** later renderings are checked, **Then** the new value is used.

---

### User Story 2 - Gloss technical terms and foreign words (Priority: P1)

Every accepted or locked glossary term, and every foreign word or phrase, gets a short gloss at its first occurrence in each paragraph's rendering. Foreign words get their meaning. A missing gloss is detected and flagged.

**Why this priority**: Terms of art and untranslated words are exactly where the reader needs help, and today there is none.

**Independent Test**: Render a paragraph containing "existentiale", "facticity", "colo", "bei"; verify each is glossed at its first occurrence, and that removing a gloss triggers the missing-gloss flag.

**Acceptance Scenarios**:

1. **Given** a paragraph whose source contains an accepted glossary term, **When** its rendering is checked, **Then** the term is glossed at its first occurrence in that rendering.
2. **Given** a foreign word or phrase in the source ("colo", "habito", "diligo", "innan", "bei"), **When** its rendering is checked, **Then** the rendering gives its meaning at the first occurrence.
3. **Given** a term glossed in an earlier paragraph, **When** it occurs again in a later paragraph, **Then** it is glossed again at its first occurrence in that paragraph's rendering.
4. **Given** a rendering with a missing gloss, **When** it is checked, **Then** it is retried once with feedback, then flagged "missing gloss" if still missing.

---

### User Story 3 - Gloss special senses of ordinary words (Priority: P1)

Ordinary words that the glossary marks as used in a technical sense (e.g. "exists" for Dasein, "world", "alongside", "touch") are glossed the same way as technical terms.

**Why this priority**: These are the easiest words for a reader to misread, because they look ordinary.

**Independent Test**: Mark "world" as a special-sense term, render a paragraph using it in the technical sense, and verify the first occurrence is glossed. Render a paragraph using "world" in the ordinary sense and verify no gloss is demanded.

**Acceptance Scenarios**:

1. **Given** a glossary entry marked as a special sense, **When** the source uses the word in that sense, **Then** the rendering glosses it at the first occurrence in the paragraph.
2. **Given** the same word used in its ordinary sense, **When** the paragraph is checked, **Then** no gloss is required.

---

### User Story 4 - Protect terms from silent substitution (Priority: P1)

Glossary terms, approved surface forms, capitalized terms of art, and hyphenated coinages appear in the rendering unchanged, with the same spelling and capitalization. Replacing one with a neighboring term is detected; the rendering is retried once, then flagged.

**Why this priority**: These substitutions change meaning without being noticed ("phenomenal" → "phenomenological", "Being" → "being", "primordially" → "originally").

**Independent Test**: Render passages containing each neighbor pair; verify every substitution is detected, retried once, and flagged if it persists.

**Acceptance Scenarios**:

1. **Given** a source containing "phenomenal", **When** the rendering says "phenomenological", **Then** a term violation is recorded.
2. **Given** a source containing "Being-present-at-hand", **When** the rendering says "being present-at-hand", **Then** a violation is recorded (capitalization is meaningful).
3. **Given** a rendering with a term violation, **When** it is checked, **Then** it is retried once with feedback, then flagged if the violation remains.
4. **Given** a locked glossary term, **When** any rendering is accepted, **Then** that term appears verbatim wherever the source has it.

---

### User Story 5 - See check results on request (Priority: P2)

Each paragraph's check results (overlap, missing glosses, term violations, length ratio) can be opened on request and are hidden by default.

**Why this priority**: The reader should not see more clutter (Principle XII), but should be able to see why a rendering was flagged.

**Independent Test**: Open the check results for a flagged and an unflagged paragraph; verify the contents and that nothing is shown until asked.

**Acceptance Scenarios**:

1. **Given** a paragraph, **When** the reader asks for its check results, **Then** overlap, missing glosses, term violations, and length ratio are shown.
2. **Given** no request, **When** the paragraph is shown, **Then** only a flag (if the rendering failed a check) is visible.

---

### User Story 6 - Evaluate on the §12 case (Priority: P2)

The §12 paragraphs become an evaluation case with must-preserve claims, required terms, required glosses, and forbidden substitutions. It lives in the git-ignored local fixtures folder because the translation is under copyright.

**Why this priority**: It turns observed failures into a repeatable score.

**Independent Test**: Run the evaluation on §12 and verify per-paragraph and overall scores against each category, and that the case file is not tracked by version control.

**Acceptance Scenarios**:

1. **Given** the §12 case file, **When** the evaluation runs, **Then** it reports must-preserve claims kept, required terms present, required glosses present, and forbidden substitutions found.
2. **Given** the repository, **When** it is inspected, **Then** the copyrighted §12 text is not tracked.
3. **Given** a change to the rendering instructions, **When** the evaluation is run, **Then** the results are recorded as Principle X requires.

### Edge Cases

- A term that appears in the source only in a heading or a footnote.
- A paragraph rendered in several chunks: first occurrence is per paragraph, not per chunk.
- A term whose approved surface forms include inflected variants.
- A foreign word that is also an English word ("bei", "in").
- A source passage so short or so technical that low overlap is impossible; the check may be waived per passage with a visible reason.
- A retry that fixes one problem but introduces another: it still counts as the one retry, and the remaining problems are flagged.
- A very long rendering for a short source (length ratio over the range).
- The model call fails during a retry: the first attempt is shown, flagged as unverified.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: After each rendering is produced, the system MUST compute its overlap with the source passage and compare it with a configurable threshold.
- **FR-002**: A rendering above the threshold MUST be retried once with feedback naming the problem; if it is still above, it MUST be shown with a "too close to source" flag and never as a normal rendering.
- **FR-003**: Every accepted or locked glossary term and every foreign word or phrase in a paragraph's source MUST be glossed at its first occurrence in that paragraph's rendering, with foreign words given their meaning.
- **FR-004**: Words the glossary marks as used in a technical sense MUST be glossed as in FR-003 when the source uses them in that sense.
- **FR-005**: The system MUST detect missing glosses and flag them.
- **FR-006**: Glossary terms, approved surface forms, capitalized terms of art, and hyphenated coinages MUST appear in the rendering with the same spelling and capitalization as in the source or glossary.
- **FR-007**: The system MUST detect substitution of a neighboring term, including the pairs phenomenal/phenomenological, ontical/ontological, existential/existentiell, Being/being, and primordial/original, and any pair the reader adds to the glossary.
- **FR-008**: A rendering with a term violation or missing gloss MUST be retried at most once with feedback, then flagged if the problem remains.
- **FR-009**: No rendering that fails a check MUST be shown as clean. Each failing rendering MUST be retried at most once and then flagged. Retried attempts MUST be kept as versions (Principle IV).
- **FR-010**: Each paragraph's check results (overlap, missing glosses, term violations, length ratio) MUST be viewable on request and hidden by default. A flagged rendering MUST show an unobtrusive flag.
- **FR-011**: Glosses MUST be visually distinguishable from the rendering text so the reader can tell the rendering from added explanation, and MUST be labeled AI-generated (Principles I, II).
- **FR-012**: A retry's result MUST be re-checked, and every check result MUST be stored with the rendering and its provenance (Principle III).
- **FR-013**: Retried renderings MUST follow the cost rules of Principle VII: retries count toward the estimate shown before a multi-paragraph render, and cached results MUST NOT be paid for twice.
- **FR-014**: The system MUST provide an evaluation scoring mode that measures, per case: must-preserve claims kept, required terms present, required glosses present, forbidden substitutions found, source overlap, and length ratio.
- **FR-015**: Evaluation cases MUST be loadable from the git-ignored local fixtures folder, and the system MUST NOT commit or bundle copyrighted case text (Principle VI).
- **FR-016**: The checks, retries, and scoring MUST work with whatever rendering instructions are installed and MUST NOT depend on or alter their content.
- **FR-017**: The rendering faithfulness rules of Principle I MUST stay in force: a retry MUST NOT add examples, critique, or interpretive content to achieve a lower overlap.
- **FR-018**: Automated tests for the checks MUST run offline with recorded or synthetic renderings (Principle XI).

### Key Entities

- **Check result**: per rendering, overlap, length ratio, glosses found and missing, term violations, and the flags raised.
- **Flag**: a visible marker on a rendering that failed a check after its retry ("too close to source", "missing gloss", "term changed").
- **Protected term set**: for a document, the glossary terms, approved surface forms, special-sense words, capitalized terms of art, hyphenated coinages, and known neighboring-term pairs.
- **Evaluation case**: source passages with must-preserve claims, required terms, required glosses, and forbidden substitutions.
- **Evaluation score**: the results of running a case against a rendering and the rendering instructions version used.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the §12 case: zero forbidden substitutions in accepted renderings.
- **SC-002**: On the §12 case: 100% of glossary terms and foreign words are glossed at first occurrence per paragraph.
- **SC-003**: On the §12 case: median overlap with the source is 40% or less.
- **SC-004**: On the §12 case: length ratio of every rendering to its source is between 1.0 and 1.6.
- **SC-005**: On the full evaluation set: at least 90% of must-preserve claims are kept.
- **SC-006**: On the full evaluation set: 100% of locked terms appear verbatim.
- **SC-007**: No rendering that fails a check is shown as clean: each is retried at most once, then flagged. This holds for 100% of renderings in the evaluation set.
- **SC-008**: A reader can tell from the paragraph alone whether it was flagged, without opening check results.

## Assumptions

- This amends the rendering behavior of feature 001 and builds on the glossary and sentence-aligned renderings already there, under constitution 2.0.0.
- The rendering instructions are hand-authored by the project owner and replaced separately; this feature builds the checks, retries, and evaluation scoring around them and does not write their content.
- "Overlap" means the share of the rendering's word sequences (of a configured length) that also occur in the source passage; the exact measure and default threshold are chosen in planning so SC-003 can be met.
- The neighbor-pair list starts with the pairs named in FR-007 and is extendable per glossary.
- A foreign word is any word or phrase in the source that is not English; detection starts from the glossary and a document-level list the reader can edit.
- The length-ratio target applies to renderings checked in the evaluation case; elsewhere it is reported but does not by itself flag a rendering.
- The §12 case file is created and kept by the project owner in the git-ignored local fixtures folder; committed tests use public-domain or synthetic passages.
- Out of scope: writing or changing the rendering instructions, and any non-English source.
