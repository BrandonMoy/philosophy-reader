# Feature Specification: Enforce Rendering Quality

**Feature Branch**: `003-rendering-quality` (spec directory; no branch hook is configured)

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Enforce rendering quality: genuine plain-English renderings with glosses and no silent term changes. Testing on Being and Time §12 showed renderings nearly identical to the source (copyedits, not plain English), with no glosses for technical terms ('existentiale', 'categorial', 'ontical', 'present-at-hand', 'facticity', 'primordial'), untranslated foreign words ('colo', 'habito', 'diligo', 'innan', 'bei'), and silent substitutions that change meaning ('phenomenal' → 'phenomenological' twice, 'Being-present-at-hand' → 'being present-at-hand', 'primordially' → 'originally')."

## Terminology used in this spec

- **Check**: an automatic test run on a rendering after it is produced: source overlap, glosses, term protection, length ratio.
- **Overlap**: the share of a rendering's word trigrams (lowercased, punctuation stripped, each protected term counted as one token) that also appear in its source paragraph.
- **Gloss**: a short explanation of a term or foreign word, kept as data separate from the rendering text and drawn by the app beside the first occurrence in that paragraph's rendering.
- **Accepted term**: any glossary entry that has not been removed, whether AI-suggested or reader-edited.
- **Locked term**: an accepted entry the reader added or edited. There is no separate accept or lock action.
- **Special-sense word**: an ordinary word the glossary marks as sometimes used in a technical sense.
- **Protected term**: a glossary term (accepted or locked), an approved surface form, a capitalized term of art, or a hyphenated coinage, which must appear unchanged.
- **Neighboring term**: a different word easily confused with a protected term (phenomenal/phenomenological, ontical/ontological, existential/existentiell, Being/being, primordial/original).
- **Flagged rendering**: a rendering that failed a check after its one retry; it is shown with a visible flag, never as a normal rendering.
- **Rendering instructions**: the hand-authored file `render_philosophy.md`, sent to the model every time it renders a paragraph; it defines what a plain-English rendering is. The owner writes it; this feature does not.

## Clarifications

### Session 2026-12-13

- Q: Should the rendering instructions write glosses into the sentences? → A: No. Glosses go in the output's gloss fields.
- Q: Should a rendering read damaged text as intended? → A: Yes, when it is clear, but never silently: the reading is recorded and marked.
- Q: When should ambiguity be flagged? → A: Only when the wording itself is ambiguous, the plain rendering cannot settle it without adding to the source, and nothing else in the chapter settles it. Not for differing interpretations.
- Q: What do "accepted" and "locked" glossary terms mean, given that entries are only AI-suggested or reader-edited? → A: Accepted = every entry not removed; locked = entries the reader added or edited. No new actions.
- Q: Are glosses written into the rendering sentence or kept apart from it? → A: Kept separate; the app draws them muted beside the term, labeled AI-generated and toggleable. Overlap and length ratio are measured without them.
- Q: Who decides whether a special-sense word is used in its technical sense? → A: The model declares it for each paragraph: it either glosses the word or states it is used in the ordinary sense. The check flags only silence.
- Q: What happens to renderings made before these checks existed? → A: They are checked locally when a chapter is opened, and the reader is offered a re-render of all failing paragraphs after an estimate and confirmation.
- Q: How is the overlap check waived for passages that cannot be reworded? → A: By an automatic rule (very short passage, or mostly protected terms and quotations); the reason is shown in check results. No manual dismissal.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reject near-copies (Priority: P1)

A rendering that mostly repeats its source's word sequences is not accepted as a plain-English rendering. It is retried once with feedback saying it was too close to the source. If the retry is still too close, it is shown with a "too close to source" flag and never as a normal rendering.

**Why this priority**: A near-copy defeats the product's purpose. Today these pass unnoticed.

**Independent Test**: Feed in a rendering that is a light copyedit of its source; verify one retry with feedback, then the flag if it is still too close. Feed in a genuinely reworded rendering; verify it passes.

**Acceptance Scenarios**:

1. **Given** a rendering whose overlap with its source paragraph is above the configured threshold (default 0.70), **When** it is checked, **Then** it is retried once with feedback naming the problem.
2. **Given** the retry is below the threshold, **When** it is checked, **Then** it is shown as a normal rendering and the first attempt is kept in history.
3. **Given** the retry is still above the threshold, **When** it is checked, **Then** it is shown with a "too close to source" flag and is never presented as clean.
4. **Given** the reader changes the threshold, **When** later renderings are checked, **Then** the new value is used.
5. **Given** a passage that is very short, or mostly protected terms and quotations, **When** its rendering is checked, **Then** the overlap check is waived, no retry is made for overlap, and the check results state why.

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
5. **Given** a rendering with glosses, **When** it is shown, **Then** each gloss is muted, beside its term, labeled AI-generated, and can be switched off without changing the rendering text.

---

### User Story 3 - Gloss special senses of ordinary words (Priority: P1)

Ordinary words that the glossary marks as used in a technical sense (e.g. "exists" for Dasein, "world", "alongside", "touch") are glossed the same way as technical terms.

**Why this priority**: These are the easiest words for a reader to misread, because they look ordinary.

**Independent Test**: Mark "world" as a special-sense term, render a paragraph using it in the technical sense, and verify the first occurrence is glossed. Render a paragraph using "world" in the ordinary sense and verify no gloss is demanded.

**Acceptance Scenarios**:

1. **Given** a glossary entry marked as a special sense, **When** the source uses the word in that sense, **Then** the rendering glosses it at the first occurrence in the paragraph.
2. **Given** the same word used in its ordinary sense, **When** the model declares that sense, **Then** no gloss is required and the declaration appears in the check results.
3. **Given** a special-sense word with neither a gloss nor an ordinary-sense declaration, **When** the paragraph is checked, **Then** it counts as a missing gloss.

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

### User Story 7 - Catch up older renderings (Priority: P2)

Renderings made before these checks existed are checked when their chapter is opened, and the reader can have the failing ones rendered again in one confirmed action.

**Why this priority**: The observed near-copies are already stored; without this they would look clean.

**Independent Test**: Open a chapter holding stored renderings, some failing; verify flags appear with no model call, then confirm the offered re-render and verify only the failing paragraphs are rendered and earlier versions remain.

**Acceptance Scenarios**:

1. **Given** a chapter with unchecked renderings, **When** it is opened, **Then** they are checked locally with no model call and failing ones are flagged.
2. **Given** failing renderings in the chapter, **When** the reader is offered a re-render, **Then** an estimate is shown and nothing is sent before confirmation.
3. **Given** the reader dismisses the offer, **When** they keep reading, **Then** nothing is blocked and the flags remain.
4. **Given** a confirmed re-render, **When** it finishes, **Then** earlier versions are kept and paragraphs that still fail are flagged.

### Edge Cases

- A term that appears in the source only in a heading or a footnote.
- A paragraph rendered in several chunks: first occurrence is per paragraph, not per chunk.
- A term whose approved surface forms include inflected variants.
- A foreign word that is also an English word ("bei", "in").
- A source passage so short or so technical that low overlap is impossible; the overlap check is waived automatically with a visible reason.
- A rendering the reader has edited: it is checked and flagged like any other, but never re-rendered in bulk.
- A rendering of text that has since been corrected (feature 002): it is out of date, and is checked against the text it was made from only when that text is still the current one.
- A retry that fixes one problem but introduces another: it still counts as the one retry, and the remaining problems are flagged.
- A very long rendering for a short source (length ratio over the range).
- The model call fails during a retry: the first attempt is shown, flagged as unverified.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: After each rendering is produced, the system MUST compute its trigram overlap with the source paragraph and reject it when above a configurable threshold (default 0.70), except where the automatic waiver applies (very short passage, or mostly protected terms and quotations). The waiver and its reason MUST appear in the check results.
- **FR-002**: A rendering above the threshold MUST be retried once with feedback naming the problem; if it is still above, it MUST be shown with a "too close to source" flag and never as a normal rendering.
- **FR-003**: Every accepted glossary term and every foreign word or phrase in a paragraph's source MUST be glossed at its first occurrence in that paragraph's rendering, with foreign words given their meaning. Glosses MUST be stored separately from the rendering text. Foreign words MUST be detected from the glossary, bracketed spans, italic text in the PDF, and a non-English word check. For a word found only by the last three, the model MAY instead declare that it is not foreign, and that declaration MUST be viewable in the check results. A glossary entry with no gloss text cannot be glossed: it MUST NOT count as missing, and the check results MUST say so.
- **FR-004**: For each special-sense word in a paragraph's source, the model MUST either gloss it as in FR-003 or declare it used in the ordinary sense. A word with neither MUST count as a missing gloss. The declaration MUST be viewable in the check results.
- **FR-005**: The system MUST detect missing glosses and flag them.
- **FR-006**: Glossary terms, approved surface forms, capitalized terms of art, and hyphenated coinages MUST appear in the rendering with the same spelling and capitalization as in the source or glossary.
- **FR-007**: The system MUST detect substitution of a neighboring term, including the pairs phenomenal/phenomenological, ontical/ontological, existential/existentiell, categorial/categorical, Being/being, and primordial/original, and any pair the reader adds to the glossary. The built-in pairs MUST be configurable in a data file. A substitution is flagged when the source has one form and the corresponding part of the rendering has the other.
- **FR-008**: A rendering with a term violation, a missing gloss, or an unmarked reading (FR-021) MUST be retried at most once with feedback, then flagged if the problem remains.
- **FR-009**: No rendering that fails a check MUST be shown as clean. Each failing rendering MUST be retried at most once, with the failed checks listed in the request, and then stored and flagged. Retried attempts MUST be kept as versions (Principle IV).
- **FR-010**: Each paragraph's check results (overlap, missing glosses, term violations, length ratio) MUST be viewable on request and hidden by default. A flagged rendering MUST show an unobtrusive flag, shown by default, that the reader can switch off (Principle XII).
- **FR-011**: Glosses MUST be drawn beside their term, visually distinct from the rendering text, labeled AI-generated, and switchable off, without changing the rendering text (Principles I, II, XII). Overlap and length ratio MUST be computed on the rendering text without glosses.
- **FR-012**: A retry's result MUST be re-checked, and every check result MUST be stored as the rendering's quality record with its provenance, including the version of `render_philosophy.md` (Principle III).
- **FR-013**: Retried renderings MUST follow the cost rules of Principle VII: retries count toward the estimate shown before a multi-paragraph render, and cached results MUST NOT be paid for twice.
- **FR-014**: Evaluation cases MUST be YAML files carrying required glosses and forbidden substitutions, among other expectations. The system MUST provide an evaluation scoring mode whose report measures, per case: must-preserve claims kept, required terms present, required glosses present, forbidden substitutions found, source overlap, and length ratio.
- **FR-015**: Evaluation cases MUST be loadable from the git-ignored local fixtures folder, and the system MUST NOT commit or bundle copyrighted case text (Principle VI).
- **FR-016**: The checks, retries, and scoring MUST work with whatever rendering instructions are installed and MUST NOT depend on or alter their content.
- **FR-017**: The rendering faithfulness rules of Principle I MUST stay in force: a retry MUST NOT add examples, critique, or interpretive content to achieve a lower overlap.
- **FR-018**: Automated tests for the checks MUST run offline with recorded or synthetic renderings (Principle XI).
- **FR-021**: When a rendering reads damaged source text as something else, the reading MUST be recorded and visibly marked on the rendering, showing what the source has and what it was read as, labeled AI-generated. It MUST NOT change the source text (Principle II). A reading that cannot be placed on the rendering, or a damaged-looking source word that is neither kept nor reported, is an unmarked reading: it MUST be retried once and then flagged. Detection of unreported readings is partial.
- **FR-022**: An ambiguity note MUST be recorded only when the wording itself can be read two ways, the rendering cannot settle it without adding to the source, and nothing else in the chapter settles it. It MUST be drawn beside the words, apart from the rendering text, and labeled as AI-generated interpretation (Principle I). *(Feature 004 carries these notes in its notes panel: see [specs/004-sentence-focus-view/spec.md](../004-sentence-focus-view/spec.md).)*
- **FR-019**: Stored renderings that have no check results MUST be checked locally, with no model call, when their chapter is opened.
- **FR-020**: When a chapter has failing renderings that have not been retried, the system MUST offer to render them again: one dismissible, non-blocking offer with an estimate, and no model call before confirmation. Reader-edited renderings MUST be left out.

### Key Entities

- **Check result**: per rendering, overlap (or the waiver and its reason), length ratio, glosses found and missing, ordinary-sense declarations, term violations, and the flags raised.
- **Gloss**: per rendering, the term or foreign word, its explanation, and where in the rendering it attaches.
- **Flag**: a visible marker on a rendering that failed a check after its retry ("too close to source", "missing gloss", "term changed", "unmarked guess", "unverified").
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
- The rendering instructions (`render_philosophy.md`) are hand-authored by the project owner and replace the current paragraph instructions when supplied; this feature builds the checks, retries, and evaluation scoring around them and does not write their content.
- The 0.70 threshold rejects near-copies; SC-003's median of 40% is a separate, stricter target measured in evaluation.
- The neighbor-pair list starts with the pairs named in FR-007 and is extendable per glossary.
- A foreign word is any word or phrase in the source that is not English; the reader can add one to the glossary. Italics exist only for PDFs whose text layer records them, which scanned books often do not.
- The length-ratio target applies to renderings checked in the evaluation case; elsewhere it is reported but does not by itself flag a rendering.
- Builds on feature 002 (source repair): the source passage of a rendering means the effective text (the extraction plus the corrections in force).
- The §12 case file is created and kept by the project owner in the git-ignored local fixtures folder; committed tests use public-domain or synthetic passages.
- Out of scope: writing or changing the rendering instructions, and any non-English source.
