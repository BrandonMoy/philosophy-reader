# Feature Specification: Sentence Focus View with Ambiguity Notes and Zoomable Context

**Feature Branch**: `004-sentence-focus-view` (spec directory; no branch hook is configured)

**Created**: 2026-12-13

**Status**: Draft

**Input**: User description: "Sentence focus view with ambiguity notes and zoomable context. Under amended constitution principles I, III, and XII. Builds on feature 001 (sentence-aligned renderings, glossary), source repair (feature 002), and rendering quality (feature 003). Feedback from a philosophy reader: readers of Heidegger struggle with ambiguous words and sentences; they need to understand what a sentence means in its paragraph, section, and the book, zooming in and out; and the page should be less dense, with the current sentence standing out and everything around it grayed out."

## Terminology used in this spec

- **Focus view**: a single-column reading view of the source text in which one sentence (or contiguous run) is at full contrast and everything else is dimmed.
- **Focused sentence / run**: the sentence, or contiguous run of sentences, currently at full contrast.
- **Side-by-side view**: the paired source and rendering rows from feature 001; kept as a toggle.
- **Note**: a short, structured, interpretive annotation anchored to a span of the focused sentence. Kinds: *term sense*, *scare quotes*, *ambiguity*, *etymology*, *cross-reference*.
- **Context level**: one of three collapsible interpretive explanations of the focused sentence: *In this paragraph*, *In this section*, *In the book*.
- **Interpretation label**: the visible label marking a note or context level as interpretation, not as what the text says (Principle I).
- **Move line**: the one-line note of what a paragraph does (called the role note in feature 001).
- **Book outline**: the picture of the whole work built from the section outlines of units the reader has read, plus the table of contents.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Read one sentence at a time in focus view (Priority: P1)

The reader opens a chapter in focus view, now the default. The source text is shown in one column. The focused sentence is at full contrast, the rest of its paragraph is dimmed, and other paragraphs are dimmed further; both levels can be adjusted. The reader moves sentence by sentence with `j`/`k` or the arrow keys, or clicks a sentence to focus it. A side panel shows the focused sentence's plain-English rendering. The side-by-side view remains available as a toggle.

**Why this priority**: This is the core change: a calmer page with one clear point of attention (Principle XII).

**Independent Test**: Open a rendered chapter in focus view; move focus with the keys and the mouse; verify dimming, the side panel content, and that the toggle returns to side-by-side.

**Acceptance Scenarios**:

1. **Given** a rendered chapter, **When** it is opened, **Then** focus view is shown by default with the first sentence focused.
2. **Given** a focused sentence, **When** the reader presses `j` or the down arrow (`k` or up arrow), **Then** focus moves to the next (previous) sentence, crossing paragraph boundaries.
3. **Given** focus view, **When** the reader clicks any sentence, **Then** that sentence becomes focused.
4. **Given** a focused sentence, **When** the side panel is shown, **Then** it contains the rendering of the sentence (or of the rendered sentences covering it) labeled as AI-generated, with the source sentence still visible in the main column.
5. **Given** the dimming levels are adjusted, **When** focus moves, **Then** the same levels apply and persist between sessions.
6. **Given** focus view, **When** the reader toggles to side-by-side, **Then** the paired rows view from feature 001 is shown at the same position, and the toggle returns to focus view at the same sentence.

---

### User Story 2 - See notes on ambiguity and special senses (Priority: P1)

The focused sentence shows structured notes where relevant, each anchored to a span of the sentence and highlighted when hovered. Note kinds: term sense (which sense of a word is in play), scare quotes (a word used in a special or loaded sense), ambiguity (grammatical or interpretive, with the competing readings stated briefly), etymology (flagged when disputed), and cross-reference (a concept explained earlier or later, with a jump link when the location is known).

**Why this priority**: Ambiguity and special senses are the reason readers get stuck on this kind of text; notes are the help the amendment to Principle I now permits, as labeled interpretation.

**Independent Test**: Focus the §12 sentences with known notes; verify each note kind appears, is anchored to the right words, highlights them on hover, and carries the interpretation label.

**Acceptance Scenarios**:

1. **Given** a sentence with a note, **When** it is focused, **Then** the note appears with its kind, a short statement, and the interpretation label.
2. **Given** a note anchored to a span, **When** the reader hovers or focuses the note, **Then** that span in the sentence is highlighted.
3. **Given** an ambiguity note, **When** it is shown, **Then** it states the competing readings briefly and does not choose one as "what the text says".
4. **Given** an etymology note on a disputed derivation, **When** it is shown, **Then** it is marked as disputed.
5. **Given** a cross-reference note whose target location is known, **When** the reader activates its link, **Then** focus jumps to that location and can return to where it came from.
6. **Given** a sentence with no notes, **When** it is focused, **Then** nothing is shown for notes (no empty box).

---

### User Story 3 - Zoom the context from sentence to book (Priority: P1)

Below the focused sentence are three collapsible levels: *In this paragraph* (the sentence's role in the paragraph's argument), *In this section* (how it advances the section's argument), and *In the book* (how it connects to the larger project and where the idea returns). Every level is labeled as interpretation. Each loads on demand and is cached; returning to a sentence shows already-loaded levels instantly.

**Why this priority**: Understanding a sentence in its paragraph, section, and book is the second main need named in the feedback.

**Independent Test**: Expand each level on a sentence, then move away and back; verify content, labels, anchors, timing, and instant return from cache.

**Acceptance Scenarios**:

1. **Given** a focused sentence, **When** the reader expands *In this paragraph*, **Then** a short explanation of the sentence's role in the paragraph's argument appears, labeled as interpretation.
2. **Given** a focused sentence, **When** the reader expands *In this section* or *In the book*, **Then** the corresponding explanation appears, labeled as interpretation.
3. **Given** a level that has been loaded, **When** the reader returns to the sentence, **Then** the level is shown immediately without a new model call.
4. **Given** a level not yet loaded, **When** the reader expands it, **Then** a cost estimate is shown if the call is metered and the reader has not turned estimates off for single calls (see Assumptions), and a loading state is shown until it arrives.
5. **Given** any context level, **When** it is shown, **Then** it names the source sentence it is anchored to and is never visually mixed with the rendering.

---

### User Story 4 - A less dense page everywhere (Priority: P2)

Per-paragraph actions (regenerate, redo sentence, edit, copy, page view) appear only on hover or focus. Version arrows are hidden when only one version exists. The move line appears once per paragraph even when it was rendered in parts. Text width is about 65–75 characters with generous line and paragraph spacing.

**Why this priority**: It applies Principle XII's amended rule to the existing views, so it is valuable on its own, but the focus view does not depend on it.

**Independent Test**: Open both views; verify actions are absent until hover or focus, version arrows are hidden for single versions, a split paragraph shows its move line once, and measured line width falls within the target.

**Acceptance Scenarios**:

1. **Given** a paragraph, **When** the pointer is not over it and it is not focused, **Then** no per-paragraph action or metadata control is visible.
2. **Given** the pointer enters or keyboard focus reaches the paragraph, **When** it does, **Then** the actions appear and remain reachable by keyboard.
3. **Given** a rendering with one version, **When** it is shown, **Then** no version arrows are visible.
4. **Given** a paragraph rendered in several parts, **When** it is shown, **Then** its move line appears once.
5. **Given** the default font size, **When** text is shown, **Then** lines are about 65–75 characters wide with generous spacing.

---

### User Story 5 - Book-level context from what has been read (Priority: P2)

The *In the book* level is built from the section outlines of the units the reader has read plus the table of contents. When too little of the book has been processed, it says so rather than speculating, and offers to pre-read the table of contents and section titles.

**Why this priority**: A book-level explanation from nothing would be speculation; honesty here protects trust in the whole feature.

**Independent Test**: Request the book level in a document with one unit read, then after pre-reading the table of contents; verify the first says it lacks material and offers pre-read, and the second produces an explanation.

**Acceptance Scenarios**:

1. **Given** too little of the book has been processed, **When** the reader opens *In the book*, **Then** it says what is missing instead of giving an explanation, and offers to pre-read the table of contents and section titles.
2. **Given** the reader accepts the offer, **When** the pre-read finishes (after any cost confirmation), **Then** *In the book* can be produced and says which units it draws on.
3. **Given** a book-level explanation, **When** it mentions where an idea returns, **Then** it refers only to units that have been processed or listed in the table of contents.

---

### User Story 6 - Keyboard control (Priority: P3)

`n` shows or hides notes, `z` and `Shift+z` zoom out and in through the context levels, and `Esc` leaves focus.

**Why this priority**: Convenience on top of working features; the basic `j`/`k` movement is already in story 1.

**Independent Test**: Use each key and verify its effect without the mouse.

**Acceptance Scenarios**:

1. **Given** a focused sentence, **When** `n` is pressed, **Then** notes are shown or hidden.
2. **Given** a focused sentence, **When** `z` or `Shift+z` is pressed, **Then** the context levels open or close one step at a time in the stated direction.
3. **Given** focus view, **When** `Esc` is pressed, **Then** the focused sentence is released: dimming is removed and the panel closes.

### Edge Cases

- Headings and list-like sentences ("First, the 'in-the-world'.") are focusable and handled as sentences.
- A focused run that crosses a page break keeps its page marker visible as a location, not as text.
- A sentence whose rendering failed or is flagged: the panel shows the failure or flag, not a normal rendering, and offers retry.
- Very long sentences: the focused text is scrollable into view without covering the panel.
- Sentences with no notes: nothing is shown.
- Renderings made before this feature have no notes: the reader is offered regeneration to add them; existing renderings are not changed.
- A sentence in a repaired source (feature 002): corrections and uncertain spans remain marked in focus view.
- A chapter not yet rendered: focus view shows the source and offers rendering.
- Offline: cached notes and levels remain readable; loading new ones says the network is needed (Principle VI).
- The reader's window is small (1366×768): panel and controls must not cover the text.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Focus view MUST be the default reading view for a rendered chapter, showing the source text in a single column. The side-by-side view MUST remain available as a toggle, keeping the reader's position.
- **FR-002**: In focus view, the focused sentence or contiguous run MUST be shown at full contrast, the rest of its paragraph dimmed, and other paragraphs dimmed further. Both dimming levels MUST be adjustable and persist.
- **FR-003**: `j`/`k` and the arrow keys MUST move focus one sentence at a time across paragraph and page boundaries; clicking a sentence MUST focus it.
- **FR-004**: A side panel MUST show the plain-English rendering of the focused sentence, labeled AI-generated, with the source remaining visible (Principle II).
- **FR-005**: Moving focus MUST update dimming and the side panel without a model call when the content is cached.
- **FR-006**: The focused sentence MUST show structured notes where relevant. Supported kinds: term sense, scare quotes, ambiguity, etymology, and cross-reference.
- **FR-007**: Each note MUST be anchored to a span of the focused sentence, record the source sentence span it refers to and its provenance as renderings do, and highlight its span when hovered or focused (Principle III).
- **FR-008**: Ambiguity notes MUST state the competing readings briefly and MUST NOT present one as what the text says. Etymology notes MUST be marked disputed where the derivation is disputed.
- **FR-009**: Cross-reference notes MUST include a jump link when the target location is known and MUST allow returning to the origin.
- **FR-010**: A sentence with no notes MUST show nothing for notes.
- **FR-011**: The system MUST offer three collapsible context levels below the focused sentence: *In this paragraph*, *In this section*, *In the book*. Each MUST load on demand and be cached; revisiting shows cached levels instantly.
- **FR-012**: Every note and context level MUST carry the interpretation label, be visually distinct from the rendering, and be anchored to its source sentence (Principle I). Interpretive content MUST NOT be presented as what the text says.
- **FR-013**: Context levels MUST be generated and stored with the same provenance as renderings (model, instructions version, inputs by hash) and MUST be regenerable and versioned (Principles III, IV).
- **FR-014**: Loading an uncached level or note set that incurs a metered model call MUST follow the cost and confirmation rules of Principle VII, and cached results MUST NOT be paid for twice.
- **FR-015**: *In the book* MUST be built from the section outlines of units the reader has read plus the table of contents. When too little is available, it MUST say so instead of speculating and MUST offer to pre-read the table of contents and section titles. It MUST state which units it draws on.
- **FR-016**: Per-paragraph actions (regenerate, redo sentence, edit, copy, page view) and similar metadata controls MUST appear only on hover or keyboard focus, in every view, and MUST remain keyboard-reachable (Principle XII).
- **FR-017**: Version arrows MUST be hidden when only one version exists.
- **FR-018**: The move line MUST appear once per paragraph even when the paragraph was rendered in parts.
- **FR-019**: Text width MUST be about 65–75 characters at the default size, with generous line and paragraph spacing.
- **FR-020**: `n` MUST show or hide notes; `z` and `Shift+z` MUST step through the context levels; `Esc` MUST leave focus. All focus-view functions MUST be operable by keyboard alone.
- **FR-021**: Headings, list-like sentences, runs crossing a page break, failed or flagged renderings, and very long sentences MUST be handled as stated in Edge Cases.
- **FR-022**: For renderings made before this feature, the system MUST offer regeneration to add notes and MUST NOT alter or delete the existing renderings (Principle IV).
- **FR-023**: Cached notes and context levels MUST be readable with no network connection; requesting new ones offline MUST say the network is required (Principle VI).
- **FR-024**: Notes and context levels MUST be toggleable overlays, and the reader's toggle choices MUST persist (Principle XII).
- **FR-025**: Out of scope for this feature: free-form questions about a selection, the reader's own notes, and sharing.

### Key Entities

- **Focus state**: the focused sentence or run, the dimming levels, and which context levels are open.
- **Note**: kind, short text, anchored span, source sentence span, disputed flag (etymology), link target (cross-reference), and provenance.
- **Context level**: level (paragraph, section, book), text, source sentence anchor, units it draws on, and provenance; versioned and cached.
- **Book outline**: the table of contents and the section outlines of read units, with a record of which units are covered.
- **Rendering (from feature 001)**: sentence-aligned plain-English text, with flags from feature 003 and source from feature 002.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Moving focus updates the dimming and the side panel within 100 ms when content is cached.
- **SC-002**: The paragraph context level is available within 3 seconds when not cached; section and book levels within 8 seconds.
- **SC-003**: On the §12 evaluation case, notes are produced at least for: "exists", "in", and "world" (term sense); the chair-touching-the-wall sentence (ambiguity or term sense); the scare quotes on 'in' and 'obvious'; and the innan/colo/bin/bei etymology (marked disputed).
- **SC-004**: 100% of interpretive levels and notes carry the interpretation label and their source sentence anchor.
- **SC-005**: The reader can read all of §12 in focus view at 1366×768 without the panel or controls covering the text.
- **SC-006**: Returning to a sentence whose levels were loaded shows them instantly, with no model call.
- **SC-007**: With no pointer over or keyboard focus on a paragraph, 0 per-paragraph action controls are visible.
- **SC-008**: In a document with too little processed, the book level never produces an explanation; it states what is missing in 100% of such cases.

## Assumptions

- This builds on feature 001 (sentence-aligned renderings and glossary), feature 002 (source repair) and feature 003 (rendering quality), under constitution 2.0.0: Principle I (interpretive layers anchored, distinct, labeled), Principle III (spans and provenance), and Principle XII (hover/focus controls, single-sentence focus). References to "003 (glossary)" in the request are taken to mean the glossary delivered by feature 001.
- Notes and context levels are interpretation, not rendering; faithfulness rules apply to the rendering only, as amended in Principle I.
- Notes are produced when a chapter is rendered or regenerated, or on demand for a sentence; the choice is settled in planning, subject to cost confirmation under Principle VII.
- Single, small model calls for one context level may skip the confirmation step if the reader has set a per-call limit in settings; multi-paragraph operations always require an estimate and confirmation.
- Sentence boundaries and alignment are those of feature 001; where a rendered sentence covers several source sentences, the panel shows it with the covered run focused.
- Dimming levels default to values that meet WCAG AA for the focused text; dimmed text is exempt only while it is not the focus and remains legible on request (a control to show everything at full contrast).
- Out of scope: free-form Q&A about a selection (planned separately), the reader's own notes, and sharing.
