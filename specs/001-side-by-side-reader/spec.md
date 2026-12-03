# Feature Specification: Side-by-Side Reader

**Feature Branch**: `001-side-by-side-reader` (spec directory; no branch hook is configured, work currently on `main`)

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "The first version of Philosophy Reader will show two columns: the original text (extracted from a PDF or submitted by the user as text) and the translation into plain English. Translations refer to a glossary of terminology rather than translating the same term inconsistently, and the user can trace each term and sentence to the exact string in the original text that produced it. Paired rows like a diff view; hover highlighting of counterpart sentences; quiet dotted underlines for terms opening a side panel; per-paragraph menu (regenerate with presets or custom hint, version arrows, edit, copy, status); focus mode; source page numbers and 'view original page'; comfortable typography, keyboard navigation, adjustable font size. Rendering requirements: plain restatement keeping claims and hedges; terms kept and glossed consistently; one-line paragraph role notes; background kept out of the way; source always visible and in charge; translation informed by a pre-read of the whole chapter; reader baseline of an educated generalist. Chunking: reading unit = chapter (or §), translation unit = paragraph (long ones split into 2–4 sentence groups), alignment unit = sentence; two passes (chapter pre-read, then per-paragraph rendering); chapter splitting from bookmarks, then heading cues, always confirmed by the user on page thumbnails."

## Terminology used in this spec

- **Document**: one imported work (a PDF or a pasted text).
- **Reading unit**: the unit the user reads in one sitting—a chapter, or an equivalent such as a numbered § in *Being and Time*.
- **Chunk**: the unit that is rendered in one go—normally one source paragraph; a long paragraph is divided into several chunks.
- **Sentence**: the unit of alignment between source and rendering.
- **Rendering**: the AI-generated plain-English restatement of a chunk (the user's "translation").
- **Row**: one source chunk and its rendering, displayed side by side.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Read a chapter side by side with a plain-English rendering (Priority: P1)

The reader imports a PDF (or pastes text), opens a chapter, and reads it in two columns: the author's text on the left and a faithful plain-English rendering on the right. Each source paragraph sits on the same row as its rendering, top-aligned; whichever side is shorter is padded with blank space so the next row starts level on both sides. Each row carries a one-line note on what the paragraph does (e.g. "Definition; sets up the account of despair"). Hovering a sentence on either side highlights its counterpart sentence(s) on the other side.

**Why this priority**: This is the product. Without the aligned two-column view nothing else has value.

**Independent Test**: Import a public-domain chapter as pasted text, generate renderings, and verify that every source paragraph has a top-aligned rendering on the same row, every row has a role note, and hovering any sentence highlights its counterpart(s).

**Acceptance Scenarios**:

1. **Given** a chapter with rendered paragraphs, **When** the reader scrolls, **Then** each source chunk and its rendering stay on one row and remain top-aligned, with no independent scrolling of the two columns.
2. **Given** a row where the rendering is shorter than the source, **When** it is displayed, **Then** the rendering side is padded with blank space and the next row begins level on both sides (and vice versa).
3. **Given** a rendered row, **When** the reader hovers a sentence in the rendering, **Then** the source sentence(s) it covers are highlighted; **When** the reader hovers a source sentence, **Then** every rendered sentence covering it is highlighted.
4. **Given** a source paragraph that hedges ("perhaps", "in a certain sense", "not only… but"), **When** it is rendered, **Then** the rendering retains the same hedges and does not state the claim more strongly or weakly.
5. **Given** any rendering is visible, **When** the reader looks at its row, **Then** the source text of that row is also visible and the rendering is labeled as AI-generated.

---

### User Story 2 - Consistent, traceable terminology through a glossary (Priority: P1)

As the reader moves through the chapter, technical terms (e.g. *Dasein*, *ready-to-hand*, *spirit*, *the self relating itself to itself*) are kept as terms rather than paraphrased, and every occurrence is rendered the same way. Terms in the rendering carry a quiet dotted underline. Clicking one opens a right-hand panel showing the glossary entry—term, gloss, where it occurs—and lets the reader jump to the exact source string that produced that occurrence. The reader can edit a glossary entry, and their edit wins over the AI's suggestion everywhere from then on.

**Why this priority**: In philosophy the terms carry the argument. Inconsistent or flattened terms make the rendering misleading, and the traceability of terms is a core requirement in the description.

**Independent Test**: Render a chapter containing a term used at least five times and verify each occurrence uses the glossary's rendering, is underlined, and links back to the exact source occurrence; edit the gloss and verify the edited version appears and is not overwritten by later rendering.

**Acceptance Scenarios**:

1. **Given** a term listed in the glossary, **When** it appears in multiple paragraphs, **Then** every rendering keeps the term (optionally with its gloss) and never substitutes an unrelated everyday word for it.
2. **Given** a term occurrence in a rendering, **When** the reader clicks its dotted underline, **Then** the right-hand panel opens with the glossary entry and the source string for that occurrence is highlighted in the left column.
3. **Given** the reader edits a glossary entry, **When** further paragraphs are rendered or regenerated, **Then** they use the reader's version, and no automatic process overwrites, merges away, or demotes it.
4. **Given** term underlines are distracting, **When** the reader toggles them off, **Then** the underlines disappear while the glossary panel remains available.

---

### User Story 3 - Import a PDF and confirm chapter boundaries (Priority: P1)

The reader imports a PDF of a book. The system proposes chapter (reading-unit) boundaries—first from the PDF's bookmarks, then from heading cues such as larger type, "§ 9" or "Chapter"—and shows them on page thumbnails. The reader confirms or moves the boundaries before any chapter is rendered. Alternatively, the reader pastes text directly, which becomes a single reading unit (or several, if they mark boundaries).

**Why this priority**: Chapters are the reading unit and the context for the pre-read; wrong boundaries degrade every rendering. Import is a prerequisite for real use (though P1 story 1 can be tested with pasted text).

**Independent Test**: Import a public-domain PDF with bookmarks and one without; verify boundaries are proposed from bookmarks in the first and heading cues in the second, and that the reader can move, add, and remove a boundary on thumbnails before confirming.

**Acceptance Scenarios**:

1. **Given** a PDF with bookmarks, **When** it is imported, **Then** proposed boundaries follow the bookmarks and are shown on page thumbnails for confirmation.
2. **Given** a PDF without bookmarks, **When** it is imported, **Then** boundaries are proposed from heading cues, and the reader is told they are inferred.
3. **Given** proposed boundaries, **When** the reader moves, adds, or removes one and confirms, **Then** the reading units reflect the reader's choice exactly.
4. **Given** pasted text, **When** it is submitted, **Then** it is divided into paragraphs and offered as a reading unit without any page numbers.
5. **Given** a PDF with no extractable text (e.g. a scan), **When** it is imported, **Then** the reader is told the text cannot be extracted and nothing is silently rendered from empty or garbled text.

---

### User Story 4 - Control each paragraph's rendering (Priority: P2)

Each row has a small menu with: regenerate (choose a preset such as "more literal", "simpler", "keep more of the original terms", or type a custom hint), version arrows to move between earlier and later renderings, edit (correct the rendering by hand), copy, and a status indicator (pending, streaming, failed). The reader can also regenerate a single sentence. Every regeneration or edit becomes a new version; nothing is lost.

**Why this priority**: The reader needs to fix weak renderings without losing earlier ones, but the core reading flow works without it.

**Independent Test**: Regenerate one paragraph with a preset and with a custom hint, step back and forth with the version arrows, edit a sentence, copy the rendering, and confirm all earlier versions remain available.

**Acceptance Scenarios**:

1. **Given** a rendered paragraph, **When** the reader regenerates with a preset or custom hint, **Then** a new version is produced, becomes the shown version, and the previous version remains reachable with the version arrows.
2. **Given** a paragraph being rendered, **When** the reader looks at its row, **Then** the status shows pending, streaming (with text appearing progressively), or failed (with a retry action and a plain-language reason).
3. **Given** a rendered paragraph, **When** the reader edits the rendering and saves, **Then** the edit is stored as a new, user-authored version, its sentence alignment remains valid, and it is labeled as edited.
4. **Given** a rendered paragraph, **When** the reader regenerates a single sentence, **Then** only that sentence's rendering changes (as a new version of the paragraph) and the rest of the paragraph and its alignment are unchanged.
5. **Given** a rendered paragraph, **When** the reader chooses copy, **Then** the shown rendering's text is placed on the clipboard.

---

### User Story 5 - Read first, then check (focus mode) (Priority: P2)

The reader turns on focus mode. Renderings are hidden; the reader reads the source paragraph, forms their own understanding, then reveals the rendering for that one paragraph to check it. Revealing one paragraph does not reveal others.

**Why this priority**: It supports good reading practice and is the bridge to a future language-learning use, but is not needed for basic reading.

**Independent Test**: Enable focus mode on a rendered chapter and verify all renderings are hidden, that a single paragraph can be revealed by mouse or keyboard, and that other paragraphs stay hidden.

**Acceptance Scenarios**:

1. **Given** focus mode is on, **When** the chapter is shown, **Then** source text and row layout are visible but every rendering is hidden.
2. **Given** focus mode is on, **When** the reader reveals the current paragraph, **Then** only that paragraph's rendering (and role note) is shown.
3. **Given** focus mode is turned off, **When** the chapter is shown, **Then** all renderings are visible again.

---

### User Story 6 - Check the extraction against the original page (Priority: P2)

The margin shows the source's own page numbers (as printed in the book, not the PDF's file page index, where these can be determined). Next to each page marker is "view original page", which shows the image of that PDF page so the reader can check the extracted text against it.

**Why this priority**: Citing and verifying require page numbers, and extraction errors must be checkable; but reading is possible without it.

**Independent Test**: Import a PDF whose printed page numbers differ from its file page indices, verify the margin shows the printed numbers, and open "view original page" for a paragraph to see the matching page image.

**Acceptance Scenarios**:

1. **Given** an imported PDF, **When** a chapter is shown, **Then** the margin marks where each source page begins using the book's own page numbers.
2. **Given** a page marker, **When** the reader chooses "view original page", **Then** the original page image is shown without leaving the reading position.
3. **Given** a paragraph spanning a page break, **When** it is shown, **Then** the page change is marked at the point in the paragraph where it occurs.
4. **Given** printed page numbers cannot be determined, **When** the chapter is shown, **Then** the margin falls back to the PDF's page index and says so.

---

### User Story 7 - Background and sentence view, kept out of the way (Priority: P3)

When a passage presupposes background the baseline reader lacks (e.g. Hegel's dialectic, phenomenology), a short background note is available behind an unobtrusive marker, opened in the right-hand panel and never inline in the rendering. The reader can also switch between paragraph view (default) and sentence view, which lines up individual sentences using the existing alignment without new rendering.

**Why this priority**: Useful, but secondary to faithful rendering and terms.

**Independent Test**: Open a background note from a marked paragraph and confirm it appears only in the side panel, distinct from the rendering; switch to sentence view and confirm no new rendering is requested.

**Acceptance Scenarios**:

1. **Given** a paragraph with available background, **When** the reader clicks its marker, **Then** the background appears in the side panel, labeled as AI-generated background and visually distinct from the rendering.
2. **Given** a rendered chapter, **When** the reader switches to sentence view, **Then** sentences are shown aligned with their counterparts with no additional rendering cost.
3. **Given** background markers are distracting, **When** the reader toggles them off, **Then** they disappear.

---

### Edge Cases

- **Very long paragraphs** (over about 250 words, common in Heidegger): divided at sentence boundaries into groups of 2–4 sentences, each its own row, with a visible cue that the rows belong to one source paragraph.
- **Very short paragraphs** (a heading, a one-line transition): keep their own rows; they may be rendered together with neighbors for efficiency without merging rows.
- **Sentence detection pitfalls**: abbreviations ("cf.", "i.e.", "p. 34"), section signs ("§ 9"), ellipses, quotations, and foreign-language phrases must not cause false sentence breaks.
- **Footnotes, running headers, and page numbers** embedded in extracted text must not be merged into body paragraphs.
- **Hyphenation across line and page breaks** must be rejoined without altering the author's words.
- **Rendering failure or malformed alignment**: the row shows failed status with a retry; an unvalidated rendering is never displayed as if it were aligned.
- **Rendering reorders sentences** for readability: allowed within a chunk (FR-014); hovering a source sentence then highlights every rendered sentence covering it, wherever it falls in that chunk. A rendering may never pull content from a neighboring chunk.
- **Offline**: previously rendered chapters remain fully readable; actions that need new AI output say they need a connection.
- **Cost**: rendering a whole chapter or book is a multi-paragraph operation and requires an estimate and confirmation first.
- **Interrupted rendering** (app closed mid-chapter): completed paragraphs are kept; pending ones resume or can be restarted without paying again for completed work.
- **Identical re-request**: requesting a rendering with exactly the same inputs as an existing one returns the stored result rather than paying again.
- **Glossary conflict**: the pre-read proposes a term the reader has already edited—the reader's version stands.

## Requirements *(mandatory)*

### Functional Requirements

**Import and structure**

- **FR-001**: Users MUST be able to import a PDF with a text layer, or paste plain text, as a document.
- **FR-002**: The system MUST keep the imported original (or a retained copy and its fingerprint) and MUST NOT alter extracted source text after extraction.
- **FR-003**: The system MUST propose reading-unit (chapter) boundaries using, in order of preference, the PDF's bookmarks, then heading cues (larger type, "§ n", "Chapter n" and similar), and MUST show the proposal on page thumbnails for the user to confirm, move, add, or remove boundaries before any rendering of that document.
- **FR-004**: The system MUST divide each reading unit into paragraphs and paragraphs into sentences, preserving the exact source string and its position for every sentence.
- **FR-005**: The system MUST divide paragraphs longer than about 250 words at sentence boundaries into chunks of 2–4 sentences; users MUST NOT be asked to choose a chunk size.
- **FR-006**: For PDFs, the system MUST record which source page(s) each sentence comes from, using the book's printed page numbers where determinable and falling back (with notice) to the file's page index.

**Rendering**

- **FR-007**: Before rendering a chapter, the system MUST perform a pre-read of the whole reading unit producing: an outline of the chapter, a one-line role note for each paragraph, and candidate glossary terms with proposed glosses.
- **FR-008**: Each chunk's rendering MUST be informed by the chapter outline, the preceding two paragraphs, the whole chapter text (so later text can inform earlier renderings), and the glossary entries relevant to that chunk.
- **FR-009**: Renderings MUST restate the source's actual claim plainly without adding, omitting, or strengthening/weakening anything; hedges, negations, conditionals, and qualifications MUST be preserved. Renderings MUST NOT include examples, analogies, evaluation, or critique.
- **FR-010**: Renderings MUST be written for a defined baseline reader: an educated generalist who has heard of Descartes and existentialism but knows no Kant, Hegel, or phenomenology.
- **FR-011**: Technical terms in the glossary MUST be kept (not replaced by everyday substitutes) and rendered consistently across the whole document, per the glossary.
- **FR-012**: Background material (e.g. on Hegel or phenomenology) MUST be kept separate from the rendering, available only on request in the side panel, and labeled as background.
- **FR-013**: All AI-generated content (renderings, role notes, glossary suggestions, background) MUST be visibly labeled as AI-generated wherever shown or copied out as part of an export.

**Alignment and traceability**

- **FR-014**: Each rendering MUST include sentence-level alignment stating which source sentence(s) each rendered sentence covers, and alignment MUST be validated automatically before the rendering is stored or shown. Within a chunk, alignment MAY be many-to-many and MAY reorder sentences (a rendered sentence may cover several, non-adjacent source sentences of the same chunk, and a source sentence may be covered by several rendered sentences). Every source sentence in the chunk MUST be covered at least once, and no rendered sentence may cover a source sentence outside its own chunk. At the chunk level, renderings MUST cover their chunk completely and appear in source order. This matches constitution Principle III as amended (see Assumptions).
- **FR-015**: Hovering a sentence on either side MUST highlight its counterpart(s) on the other side.
- **FR-016**: Each term occurrence in a rendering MUST be traceable to the exact source string that produced it; selecting the term MUST highlight that string in the source column.
- **FR-017**: Every AI output MUST record what produced it (model, instructions version, rendering profile and version, settings, and fingerprints of all inputs) so it can be explained and regenerated later.

**Glossary**

- **FR-018**: Each document MUST have one glossary; each entry holds the term, its gloss, its origin (AI-suggested or user-edited), and its occurrences.
- **FR-019**: Users MUST be able to view, edit, add, and remove glossary entries; user edits MUST take precedence over AI suggestions and MUST NOT be overwritten, merged away, or demoted automatically.
- **FR-020**: Terms in renderings MUST be marked with a quiet dotted underline (not a bright highlight); clicking one MUST open the right-hand panel with its entry.

**Layout and reading**

- **FR-021**: The reading view MUST show source and rendering in paired rows: each source chunk top-aligned with its rendering on one row, the shorter side padded with blank space; the two columns MUST NOT scroll independently.
- **FR-022**: The source column MUST always be visible whenever any rendering is visible; no mode may show a rendering in place of its source.
- **FR-023**: Each row MUST show its one-line role note, unobtrusively.
- **FR-024**: The margin MUST show source page markers and a "view original page" action that displays that page's image for PDF documents.
- **FR-025**: Users MUST be able to switch between paragraph view (default) and sentence view without new rendering.
- **FR-026**: Focus mode MUST hide all renderings and let the user reveal them one paragraph at a time.
- **FR-027**: Typography MUST favor sustained reading: a narrow text measure, comfortable line spacing, user-adjustable font size, and contrast meeting at least WCAG AA.
- **FR-028**: Each text overlay (term underlines, hover highlighting, background markers, role notes) MUST be individually toggleable.

**Paragraph controls**

- **FR-029**: Each row MUST offer: regenerate (with presets—at minimum "more literal", "simpler", "keep more original terms"—or a custom hint), regenerate a single sentence, previous/next version, edit, copy, and a status of pending, streaming, or failed.
- **FR-030**: Every regeneration and every user edit MUST create a new version; no version may be overwritten or deleted by these actions. The user MUST be able to choose which version is shown.
- **FR-031**: User edits MUST preserve valid sentence alignment and be labeled as user-edited.
- **FR-032**: Failed renderings MUST show a plain-language reason and a retry action.

**Keyboard**

- **FR-033**: All reading functions MUST be keyboard-operable, including at minimum: `j`/`k` next/previous paragraph, `r` regenerate the current paragraph, a key to reveal the current paragraph in focus mode, keys to increase/decrease font size, a key to toggle focus mode, a key to open the glossary entry for a term in the current paragraph, and a key to close the side panel.

**Cost, privacy, offline**

- **FR-034**: Before any operation spanning more than one paragraph that uses metered credits (e.g. render a chapter), the system MUST show an estimated cost and require confirmation.
- **FR-035**: Requests with identical inputs MUST be served from previously stored results rather than paid for again; every model call MUST be logged locally with usage and estimated cost.
- **FR-036**: Previously rendered content MUST remain readable with no network connection; only source text needed for rendering may be sent to the language-model provider.

### Key Entities

- **Document**: an imported work; original file (or retained copy) and fingerprint, title, import date, extraction record.
- **Reading Unit**: a chapter or § within a document; boundaries (confirmed by the user), title, order, outline and other pre-read results.
- **Paragraph**: a source paragraph within a reading unit; order; one or more chunks.
- **Chunk**: the unit rendered at once; one paragraph or a 2–4 sentence part of a long paragraph; its role note.
- **Source Sentence**: exact source string, position in the source, page locator(s).
- **Page**: a source page; printed page number (if known), file page index, page image.
- **Rendering Version**: one version of a chunk's rendering; rendered sentences, alignment to source sentences, term occurrences, author (AI or user), status, creation time, provenance record; previous versions retained.
- **Glossary Entry**: term, gloss, origin (AI-suggested / user-edited), occurrences in source and renderings; belongs to one document.
- **Background Note**: optional, AI-generated context attached to a chunk or term; shown only in the side panel.
- **Rendering Profile**: the named, versioned set of instructions that defines rendering behavior (fidelity rules, baseline reader, presets); philosophy is the first profile.
- **Call Log Entry**: a record of a model request with usage and estimated cost.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a 20-page chapter, 100% of source paragraphs appear in paired, top-aligned rows with their renderings, and the two columns never drift out of alignment while scrolling.
- **SC-002**: 100% of displayed renderings have validated sentence alignment; hovering any sentence highlights its counterpart(s) in under 100 ms as perceived by the reader.
- **SC-003**: In an evaluation set of public-domain passages, at least 95% of renderings are judged to contain no added, omitted, or altered claims and no dropped hedges.
- **SC-004**: Across a rendered chapter, 100% of occurrences of each glossary term use the glossary's rendering, and every occurrence links to its exact source string.
- **SC-005**: For PDFs with bookmarks, at least 90% of proposed chapter boundaries need no adjustment; the reader can confirm or correct boundaries for a 300-page book in under 5 minutes.
- **SC-006**: The reader can reach any reading function—navigate, regenerate, reveal, resize text, open a glossary entry—without a mouse.
- **SC-007**: A reader matching the baseline (educated generalist, no Kant/Hegel/phenomenology) reports understanding the main claim of a paragraph after reading source and rendering in at least 80% of sampled paragraphs, versus a lower rate when reading the source alone.
- **SC-008**: Rendering a chapter a second time with unchanged inputs incurs no additional cost; the reader sees a cost estimate before every multi-paragraph rendering.
- **SC-009**: A previously rendered chapter opens and is fully readable with the network disconnected.
- **SC-010**: The first rendered paragraph of a newly started chapter begins appearing within 60 seconds of confirming the render (including the pre-read), and subsequent rows stream in without blocking reading of completed rows.

## Assumptions

- Single local user on Windows 11, using their own browser (per the constitution); no accounts or sharing.
- Source texts are in English (typically continental philosophy in translation); rendering "translates" difficult English into plain English. Foreign-language sources are out of scope for v1.
- Scanned PDFs without a text layer are out of scope for v1 (no OCR); the user is told the text cannot be extracted.
- Pasted text has no page numbers or page images; paragraphs are separated by blank lines; the whole paste is one reading unit unless the user marks boundaries.
- The glossary is per document (which satisfies "consistent across the whole chapter" and extends it to the whole book).
- Manually splitting or merging chunks is deferred to a later version; v1 uses automatic chunking only.
- Rendering is started per reading unit by the user (after a cost estimate), not automatically for a whole book on import.
- The user's chunking and rendering guidance—two passes, the chapter text shared as reusable context across all paragraph requests so the per-paragraph cost stays low, very short paragraphs grouped into one request, alignment returned as structured data—is carried forward to planning as the intended approach.
- Edits to a rendering are made sentence by sentence so that alignment stays valid; a free-form edit that cannot be aligned is not accepted as a rendering version.
- The default presets ("more literal", "simpler", "keep more original terms") are a starting set that will be refined through use.
- Copy places plain text on the clipboard with an "AI-generated" note.
- **Clarification (2026-12-02)**: Sentence alignment is many-to-many with reordering allowed *within* a chunk; chunks themselves are complete and in source order (option C). Constitution Principle III was amended accordingly before its first commit (version stays 1.0.0): contiguity and source order apply at the chunk level, and within a chunk every source sentence must be covered at least once.
