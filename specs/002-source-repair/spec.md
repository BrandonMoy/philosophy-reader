# Feature Specification: Detect Damaged Text Layers and Repair Source Text Visibly

**Feature Branch**: `002-source-repair` (spec directory; no branch hook is configured)

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Detect damaged text layers and repair source text visibly. Amends feature 001 under amended constitution Principle II. Observed on a scanned edition of Being and Time with an OCR text layer: misread letters, words run together, footnote markers fused to words, page markers spliced mid-sentence, and locators showing the PDF page index instead of the printed page. Today the rendering step silently fixes these, hiding what was corrected."

## Terminology used in this spec

- **Original extraction**: the text exactly as extracted from the imported file. It is never altered (Principle II).
- **Repaired source**: a derived layer built on the original extraction. It holds structural cleanups and individually recorded corrections, and is what renderings are made from when it exists.
- **Correction**: one change to the text, recorded as *original span → replacement*, with a confidence level (confident or uncertain) and a status: *applied* (confident, in use, not yet reviewed), *accepted*, *rejected*, or *edited*. Only applied, accepted, and edited corrections change the text in use.
- **Uncertain span**: text the repair could not fix with confidence; it stays as extracted and is visibly marked.
- **Printed page**: the page number printed in the book itself, as opposed to the file's page index.
- **Marginal pagination**: another edition's page numbers printed in the margin (e.g. "H. 54").

## Clarifications

### Session 2026-12-13

- Q: Before you review them, are confident corrections used by the reader view and by new renderings, or only after you accept each one? → A: Confident corrections apply immediately (marked, reversible); uncertain spans stay as extracted. Accepting only changes status; rejecting reverts the span and stales affected renderings.
- Q: When a paragraph still contains an uncertain span, should it be rendered anyway, or held back until you resolve that span? → A: Render anyway, flagged "covers uncertain source" with the spans listed; resolving a span stales that rendering. Guiding principle from the reader: keep user effort low so they can read, not fix AI mistakes (reviewing is always optional).
- Q: When a document is reported as damaged, should the repair offer be one action for all damaged pages (with a single cost estimate), or a per-page choice? → A: One "Repair damaged pages" action with a single estimate and one confirmation; repairing a single page stays available from its listing.
- Q: Should documents imported before this feature be scored for text quality too, and automatically? → A: Yes. They are scored automatically the next time they open, from the stored original extraction, with no model call and no cost; existing renderings are untouched until a repair is run.
- Q: Should the repair pass look only at the extracted text, or also at the page images? → A: Text only (recommended). Uncertain spans link to the page image so the reader can check them; no page images are sent to the provider (Principle VI).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Know whether the text layer is usable (Priority: P1)

When the reader imports a PDF, the app scores the quality of the extracted text page by page and says whether the document is clean, damaged, or unusable. It lists the worst pages so the reader can look at them against the page image.

**Why this priority**: Everything else depends on knowing whether the source can be trusted. Without this, damage is discovered only when a rendering looks wrong.

**Independent Test**: Import a clean PDF, a damaged OCR PDF, and a PDF whose text layer is mostly garbage. Verify the verdicts are clean, damaged, and unusable, and that the damaged verdict lists the worst pages.

**Acceptance Scenarios**:

1. **Given** a PDF with a clean text layer, **When** it is imported, **Then** the document is reported as clean and no repair is offered.
2. **Given** a PDF with an OCR text layer containing misread letters and run-together words, **When** it is imported, **Then** the document is reported as damaged and the worst pages are listed with the reason each scored poorly.
3. **Given** a PDF whose text layer is mostly unreadable, **When** it is imported, **Then** the document is reported as unusable and the reader is told repair will not be attempted.
4. **Given** a damaged document, **When** the reader opens a listed page, **Then** the page image is one action away so the extraction can be checked against it.

---

### User Story 2 - Clean up structure deterministically (Priority: P1)

Without any AI call, the app removes structural noise from the body text: page markers never appear inside sentences, footnote markers are separated from the words they were fused to and linked to their footnotes, and a paragraph that runs across a page break continues without injected text.

**Why this priority**: Page markers in mid-sentence and fused footnote markers corrupt every later step (segmentation, rendering, term matching), and the fix needs no model and costs nothing.

**Independent Test**: Import the damaged fixture and verify no page marker appears in body text, fused markers are split and linked, and cross-page paragraphs read continuously.

**Acceptance Scenarios**:

1. **Given** a page marker spliced into a sentence (e.g. "mean PDF p. 2a spatial"), **When** the document is processed, **Then** the body text reads "mean a spatial" and the page boundary is recorded as a location, not as text.
2. **Given** a footnote marker fused to a word ("demonstration1", "kind.t", "Dasein2"), **When** the document is processed, **Then** the word and marker are separated and the marker is linked to its footnote text.
3. **Given** footnote markers that are letters or symbols ("t", "ii", "*"), **When** the document is processed, **Then** they are recognized as markers only where a matching footnote exists, and are otherwise left alone.
4. **Given** a paragraph that continues over a page break, **When** the document is processed, **Then** it is one paragraph, with the break recorded as a location.

---

### User Story 3 - Repair damaged pages, with every correction recorded (Priority: P1)

For damaged pages, the reader can run a repair pass after seeing a cost estimate. It produces a repaired source. Each correction is recorded individually (original span → replacement) with a confidence level. Anything it cannot fix confidently is flagged as uncertain and left as extracted, not guessed.

**Why this priority**: This is the amendment's core: correction must be separable from guesswork.

**Independent Test**: Run the repair pass on the damaged fixture and compare against a hand-corrected sample: errors fixed, correct words untouched, uncertain spans flagged.

**Acceptance Scenarios**:

1. **Given** a damaged document, **When** the reader chooses to repair it, **Then** a cost estimate is shown and nothing is sent to the model until the reader confirms.
2. **Given** extracted "wiH", "sorne", "hurnan" and "1 myself", **When** repair runs, **Then** each becomes a recorded correction ("will", "some", "human", "I myself") with a confidence level.
3. **Given** text such as "~~s?tution of lll?ood" that cannot be recovered with confidence, **When** repair runs, **Then** it is left unchanged and flagged as an uncertain span.
4. **Given** run-together words ("itselfunderstandingly"), **When** repair runs, **Then** the split is recorded as a correction like any other.
5. **Given** correct text in other languages or coinages ("[In-sein]", "[Inheit]", "colo", "diligo", "Being-present-at-hand-along-with", Greek characters), **When** repair runs, **Then** none of it is changed.
6. **Given** a page where repair would change more than about 15% of its words, **When** repair runs, **Then** no corrections are applied to that page and it is flagged for manual review.

---

### User Story 4 - See what was corrected (Priority: P1)

In the reader, corrected spans are subtly marked, hovering one shows the original, a toggle shows the original extraction in place of the repaired text, and uncertain spans are visibly marked.

**Why this priority**: Visibility is the point. A correction the reader cannot see is the silent repair the amendment forbids.

**Independent Test**: Open a repaired page; verify marks on corrected and uncertain spans, the original on hover, and the toggle.

**Acceptance Scenarios**:

1. **Given** a repaired page, **When** it is shown, **Then** each corrected span has a subtle mark and each uncertain span has a more visible, different mark.
2. **Given** a corrected span, **When** the reader hovers or focuses it, **Then** the original text and the confidence are shown.
3. **Given** the original-extraction toggle is switched on, **When** the page is shown, **Then** the original extraction is displayed with no corrections applied, and switching it off restores the repaired view.
4. **Given** the marks overlay is turned off, **When** the page is shown, **Then** the repaired text reads without marks and the toggle and review views still work (Principle XII).

---

### User Story 5 - Rendering uses the repaired source and never repairs text without a recorded, marked reading (Priority: P1)

When a repaired source exists, renderings are made from it. The rendering step does not correct the text on its own: a rendering, of a paragraph or of a single sentence, may read clearly damaged text as intended only when each such reading is recorded and visibly marked (feature 003, research R12). Accepting or rejecting a correction marks the renderings that depend on it as stale.

**Why this priority**: It closes the gap that caused the amendment: renderings that quietly fix source errors.

**Independent Test**: Render a paragraph containing a correction; verify the rendering was made from the repaired text and records that. Reject the correction; verify the affected rendering is marked stale and nothing else is.

**Acceptance Scenarios**:

1. **Given** a document with a repaired source, **When** a paragraph is rendered, **Then** the rendering's recorded inputs identify the repaired source version used.
2. **Given** a paragraph whose extraction is damaged and has no repaired source, **When** it is rendered, **Then** the instructions to the model forbid fixing the text without reporting it, and uncertain or damaged text stays visible in the source column.
3. **Given** a rendering that depends on a correction, **When** the reader rejects or edits that correction (or accepts one that changes the text in use, such as a suggestion for an uncertain span), **Then** that rendering (and only renderings covering that span) is marked stale. Accepting an applied correction changes only its status and does not mark anything stale.

---

### User Story 6 - Review corrections (Priority: P2)

The reader can accept, reject, or edit individual corrections, accept all corrections on a page, mark an uncertain span "leave as is", or apply a page that was held for review. Their decisions are never overwritten by a later repair pass.

**Why this priority**: Corrections are proposals; the reader decides. It is lower than the P1 stories because the repaired source is usable before every correction is reviewed.

**Independent Test**: Reject one correction, edit another, accept all on a page, then re-run repair on the page; verify the decisions survive.

**Acceptance Scenarios**:

1. **Given** an applied correction, **When** the reader rejects it, **Then** the original text is used in that span and the decision is recorded.
2. **Given** an applied correction, **When** the reader edits the replacement, **Then** the edited text is used and shown as the reader's own.
3. **Given** a page with several applied corrections, **When** the reader chooses "accept all on this page", **Then** all applied corrections on that page (and only those) become accepted; uncertain spans stay flagged.
4. **Given** the reader has decided on corrections, **When** repair is run again on the same page, **Then** the earlier decisions are kept and are not overwritten.
5. **Given** an uncertain span, **When** the reader chooses "leave as is", **Then** the flag clears, the text stays as extracted, and no rendering becomes stale.
6. **Given** a page held for review, **When** the reader chooses "apply anyway", **Then** its proposals take effect as individually reversible corrections; **When** the reader chooses to leave the page as extracted, **Then** nothing changes.

---

### User Story 7 - Show the printed page (Priority: P2)

Paragraphs show the printed page number (read from headers and footers before they are stripped) and marginal pagination such as "H. 54" when present. The PDF page index appears only as a labeled fallback.

**Why this priority**: Readers cite and cross-check by printed page; showing a file index is misleading. Not required to read or repair, so P2.

**Independent Test**: Import a PDF that prints page numbers and one that does not; verify printed numbers appear in the first and the labeled fallback in the second.

**Acceptance Scenarios**:

1. **Given** a PDF whose pages print their numbers in headers or footers, **When** it is imported, **Then** paragraphs show the printed page number, not the file index.
2. **Given** a page with marginal pagination (e.g. "H. 54"), **When** it is shown, **Then** the marginal number is shown at the place where it begins and is not part of the body text.
3. **Given** a PDF with no determinable printed page numbers, **When** it is shown, **Then** locators read "PDF p. N", clearly labeled as the file page.

### Edge Cases

- Bracketed foreign words that look like OCR errors but are correct ("[In-sein]", "[Inheit]", "colo", "diligo") must never be "corrected" into English.
- Hyphenated coinages ("Being-present-at-hand-along-with") are not split or merged.
- Greek characters are kept and are not treated as noise.
- Footnote markers that are letters or symbols ("t", "ii", "*") can look like stray characters or real words.
- A page where repair would change more than about 15% of words is flagged for manual review and not applied.
- A correction crossing a page break, or touching a footnote marker.
- Re-importing the same file after corrections exist.
- A document that is damaged on a few pages only: repair runs only on the pages chosen.
- Image-only PDFs are not repaired (see Assumptions).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: On import of a PDF, the system MUST score the text-layer quality of each page and classify the document as clean, damaged, or unusable, and MUST list the worst pages with the reason for each.
- **FR-001a**: Documents imported before this feature MUST be scored automatically the next time they are opened, using only the stored original extraction. Scoring MUST NOT make a model call, cost anything, or change any existing rendering.
- **FR-002**: The system MUST NOT attempt repair of an unusable document and MUST tell the reader why.
- **FR-003**: Page markers MUST NOT appear in body text. Page boundaries MUST be kept as locations, including when they fall mid-sentence or mid-paragraph.
- **FR-004**: Footnote markers fused to words MUST be separated from the word and linked to their footnote text where the footnote can be found. Letter and symbol markers ("t", "ii", "*") MUST be recognized only where there is a corresponding footnote.
- **FR-005**: Paragraphs that continue across a page break MUST be one paragraph, without text injected at the break.
- **FR-006**: Structural cleanup (FR-003 to FR-005) MUST be deterministic and MUST NOT make any model call.
- **FR-007**: The original extraction MUST be kept unchanged and MUST remain viewable for as long as the document exists (Principles II, IV).
- **FR-008**: For a document reported as damaged, the system MUST offer one "Repair damaged pages" action covering all damaged pages, with a single cost estimate and a single confirmation before any model call is made (Principle VII). The reader MUST also be able to repair an individual page from the quality report.
- **FR-009**: Repair MUST produce a repaired source as a new derived layer. Each correction MUST be recorded individually as original span → replacement, with a confidence level, the pass that proposed it, and the provenance required by Principle III.
- **FR-010**: Corrections that cannot be made confidently MUST be left unchanged and recorded as uncertain spans; the system MUST NOT guess.
- **FR-010a**: When a repair pass finishes, its confident corrections MUST take effect immediately as *applied* corrections: the reader view and any later rendering use them, they stay marked and individually reversible, and they need no review first. Uncertain spans MUST stay as extracted. Renderings already made from the unrepaired text for the affected spans MUST be marked stale when the pass finishes (the same staleness rule as FR-017).
- **FR-011**: Repair MUST NOT change bracketed foreign words, foreign words and phrases, hyphenated coinages, or Greek characters.
- **FR-012**: If a repair would change more than a configurable share of a page's words (default about 15%), the system MUST NOT apply it, MUST keep the proposals for review, and MUST flag the page for manual review. The reader MAY choose to apply a held page's proposals anyway (each stays individually reversible) or leave the page as extracted.
- **FR-012a**: Repair MUST work from extracted text and its surrounding context only. Page images MUST NOT be sent to the model provider. Each uncertain span MUST offer the page image for the reader's own check, one action away.
- **FR-013**: In the reader, corrected spans MUST be subtly marked, uncertain spans MUST be visibly marked in a different way, hovering or focusing a corrected span MUST show its original, and a toggle MUST show the original extraction. The marks MUST be toggleable (Principle XII).
- **FR-014**: All corrections MUST be individually viewable alongside their original. Any correction text produced by a model MUST be labeled AI-generated (Principle II).
- **FR-015**: When a repaired source exists, renderings MUST be made from it, and each rendering's provenance MUST identify the repaired-source version used. The version is identified by a hash of the exact (effective) source text the rendering was made from, so any change to a correction in force yields a different version.
- **FR-016**: The rendering step MUST NOT repair source text without a recorded, marked reading. Stored source text is never changed, and corrections from the repair pass apply first. A paragraph or single-sentence rendering MAY read damage left in the effective text as intended, provided each reading is recorded and visibly marked (the recording and marking are built by feature 003, R12); until then, damaged text is rendered as written. The damaged text always stays visible in the source column as extracted.
- **FR-016a**: A paragraph that contains an uncertain span MUST still be rendered. Its rendering MUST carry an unobtrusive "covers uncertain source" flag that lists the uncertain spans (shown on hover or focus, per Principle XII). Resolving the span by a decision that changes the text in use (accepting a suggestion or editing) MUST mark that rendering stale; leaving the span as is only clears the flag and MUST NOT mark it stale.
- **FR-016b**: Reading MUST never be blocked by review. Import, repair, rendering, and reading MUST proceed without the reader accepting, rejecting, or editing any correction or uncertain span; review is always optional and every review prompt MUST be dismissible and non-modal.
- **FR-017**: Rejecting or editing a correction, or accepting one that changes the text in use, MUST mark every rendering that covers the affected span as stale, and MUST NOT mark others. Accepting an applied correction changes only its status.
- **FR-017a**: A reader MUST be able to tell that renderings are out of date without hovering over each paragraph: the unit header MUST show a count of stale renderings with a "Regenerate" action, and a stale rendering MUST also carry a quiet, always-visible cue (for example slightly muted text). The per-row "stale" chip with details appears on hover or focus (Principle XII).
- **FR-018**: The reader MUST be able to accept, reject, or edit individual corrections, accept all applied corrections on a page, and mark an uncertain span "leave as is" (which clears its flag and changes no text). Reader decisions MUST NOT be overwritten by any later repair pass or re-import. Reader-typed text MUST be labeled as the reader's own, and a model suggestion the reader accepts MUST remain labeled AI-generated.
- **FR-019**: Paragraphs MUST show the printed page number, read from headers and footers before they are removed from the text, and MUST show marginal pagination where present. The file page index MUST be shown only as a labeled fallback.
- **FR-020**: Marginal pagination MUST NOT appear in body text.
- **FR-021**: Imported text, corrections, and decisions MUST stay on the reader's machine; only text sent for a confirmed repair pass may leave it (Principle VI).
- **FR-022**: Repair test coverage MUST use public-domain or synthetic fixtures where possible; any copyrighted fixture MUST stay in the git-ignored local fixtures location and not be committed (Principle VI).

### Key Entities

- **Original extraction**: the unchanged extracted text of a document, with its extractor version and source-file hash.
- **Quality report**: per-page scores, the document verdict, and the reasons for the worst pages.
- **Repaired source**: a derived, versioned layer over the original extraction, made of structural cleanups and corrections.
- **Correction**: original span, replacement, confidence, status (applied, accepted, rejected, edited, left as is, held for review), who decided (the reader, or accepted from a model suggestion), the pass that proposed it, and provenance.
- **Uncertain span**: a flagged location in the text, left as extracted, with a note on what looked wrong.
- **Footnote link**: a marker position joined to its footnote text.
- **Page locator**: for a paragraph, its printed page, any marginal pagination, and the file page index as fallback.

## Success Criteria *(mandatory)*

The fixture set includes at least one damaged OCR PDF.

### Measurable Outcomes

- **SC-001**: Zero page markers appear in body text on the fixture set.
- **SC-002**: At least 95% of footnote markers on the fixture set are separated from their words and linked to their footnotes.
- **SC-003**: At least 95% of fixture pages are correctly classified as clean or damaged.
- **SC-004**: After repair, at least 98% of word-level OCR errors in a hand-corrected sample are fixed, and fewer than 0.5% of correct words (including foreign words and coinages) are changed.
- **SC-005**: 100% of corrections can be viewed individually alongside their original.
- **SC-006**: Printed-page locators are shown for at least 95% of paragraphs in PDFs that print page numbers.
- **SC-007**: Across the fixture set, 0 renderings are made from damaged text that the rendering step silently altered. Checked two ways: the text sent for rendering equals the effective text (original plus recorded corrections) in 100% of fixtures, and on the damaged-text evaluation cases the live evaluation finds 0 renderings that repair a source error without it being a recorded correction or a recorded, marked reading.
- **SC-008**: The reader can decide on every correction on a page (accept, reject, or edit) without leaving the reading view.
- **SC-009**: A reader can import a damaged document, run repair once (confirming the estimate), and read the whole document with no further required decisions: 0 mandatory review steps.

## Assumptions

- This amends feature 001 (side-by-side reader) under constitution 2.0.0, Principle II. Existing extraction, segmentation, and locators from 001 are extended, not replaced.
- Repair is text-only (see Clarifications). It uses a model, so it follows the cost and confirmation rules of Principle VII and the call logging of Principle III; structural cleanup does not.
- "Damaged" and "unusable" thresholds are set so SC-003 can be met; exact values are settled in planning against the fixtures.
- Out of scope: OCR of image-only PDFs (those remain "no extractable text", as in feature 001), and repairing non-English source texts.
- The default share of changed words that triggers manual review is about 15%, adjustable in settings.
- Reader decisions on corrections are stored with the document and are removed only when the whole document is deleted (Principle IV).
- A copyrighted edition used for testing (such as the Being and Time scan) is kept in the git-ignored local fixtures folder; committed tests use public-domain or synthetic damaged text.
