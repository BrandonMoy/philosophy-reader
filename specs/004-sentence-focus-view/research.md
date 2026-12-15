# Research: Sentence Focus View

Decisions marked **(deviation)** differ from the planning input or from an earlier feature; the reason is given.

## R1. How the model points at words

- **Decision** (deviation from the planning input): a note returns `source_sentence` (label, for example `s12.3`)
  and `source` (an exact substring of that sentence). The app resolves it to `char_start` / `char_end`, which are
  stored as planned.
- **Rationale**: every existing anchor works this way (`terms`, `glosses`, `readings`; 001 rule 5, 003 data
  model). Models count characters badly, and a wrong offset looks valid. A quote either matches or it does not.
- **Alternatives**: `char_start`/`char_end` in the output (silently highlights the wrong words).

## R2. A note that does not resolve

- **Decision**: the validator checks that the sentence label belongs to the part and the quote occurs in it. A
  note that fails is dropped, logged, and counted in `dropped_notes` on the version's quality record. It never
  fails alignment and never causes a repair or retry call.
- **Rationale**: the rule 003 set for annotations. A bad note must not cost a second rendering or hide a good one.

## R3. Notes replace the 003 ambiguity field

- **Decision**: `rendering-output/3` removes `ambiguities` and adds `notes` (kind `ambiguity` among them). Old
  `ambiguity` annotations are still read and shown, without a source span.
- **Rationale**: two ambiguity mechanisms would give duplicate or contradictory notes.
- **Supersedes**: 003 FR-022 and research R13 (three narrow conditions, "never a competing interpretation").
  004 FR-008 asks for competing readings stated briefly, which constitution 2.0.0 allows in a labeled layer.
- **Gloss vs. term-sense note**: a gloss (003) says what a word means and sits beside the rendering. A
  `term_sense` note says which sense is in play in this sentence and is anchored to the source. Both stay.

## R4. Where role and notes are asked for

- **Decision**: the paragraph rendering call, as planned. `render_output.md` describes the two fields. What makes
  a good note or role line is content guidance and belongs to the owner's `render_philosophy.md` (version 2.0.0).
- **Single-sentence regeneration** uses the same schema but ignores returned `notes` and `role_in_paragraph`; the
  new version carries both from its base. Notes describe the source, which did not change.
- **Reader edits** carry both unchanged, for the same reason.
- **Quality retry and alignment repair** return their own; the shown version's notes are the ones displayed.
- **Checks** read rendering sentences only; notes and role lines are not checked for overlap, glosses, or terms.

## R5. The paragraph level

- **Decision**: the panel's *In this paragraph* shows the `role_in_paragraph` of the part that holds the focused
  sentence. It arrives with the rendering, so it needs no call and no cache.
- **Limit**: a part is usually two to four sentences, so this is the role of the focused sentence's group. The
  instructions should ask it to name individual sentences where their roles differ.
- **Old renderings** (`role_in_paragraph` NULL): the level offers regeneration. That is a full rendering call and
  may take longer than SC-002's 3 s; SC-002 is met for renderings made from now on.
- **Alternatives**: a per-sentence role array (more output on every rendering; not what was asked); a separate
  paragraph call (contradicts the planning input, pays twice).
- **Move line**: still 001's `role_note` from the pre-read, shown once per paragraph (FR-018).

## R6. Section and book calls

- **Decision**: structured output `{text}`, model family from the profile (`sonnet`), `context_effort = "low"`.
  - Section: the existing cached chapter block (`block_a`: unit text and outline) plus the focused sentences.
  - Book: book map, table of contents, unit outline, and the focused sentences.
- **Logging**: purpose `background` with `prompt_id` `context_section` or `context_book`, so `model_calls` is not
  rebuilt (003's pattern).
- **No streaming**: the texts are short. In-flight requests are keyed by request hash, so a double click or a
  prefetch and a click make one call.
- **Unwritten instructions**: a prompt file at version `0.0.0` is a placeholder. The app sends nothing and the
  level says the instructions have not been written.

## R7. Cache and staleness of context layers

- **Decision**: a layer is looked up by (level, first sentence, last sentence). The newest row is shown, with no
  model call, even if the outline or book map has changed since. **Regenerate** makes a new row.
- A layer whose `source_text_sha256` differs from the current effective text is marked "made from earlier text",
  as renderings are.
- **Rationale**: FR-011 requires instant return; a new pre-read elsewhere must not cause silent re-spending.

## R8. The focused run

- **Decision**: focus moves one source sentence at a time. The run at full contrast is every sentence covered by
  the rendered sentences that cover the active one; the active sentence is marked within it. Context layers are
  keyed by the run, so moving inside a run reuses them.
- **Rationale**: FR-003 (one sentence per key) and the spec assumption "panel shows it with the covered run
  focused". No manual range selection in this feature.

## R9. Book map and contents survey

- **Decision**: `book_maps` is assembled locally (no model call) from the latest ready outline of each pre-read
  unit. A new version is added when a pre-read finishes, and on a book request if it is out of date (documents
  pre-read before this feature).
- **Contents survey**: the offered "pre-read the table of contents and section titles" is one small call over
  unit titles and heading blocks (`preread_contents.md`, a third placeholder), with estimate and confirmation. Its
  result is kept on the book map and carried into later versions.
- **Enough material**: the document has at least two units, **and** it has a contents survey or at least
  `min(3, units)` pre-read units. Otherwise no call is made and the level says what is missing.
- **"Read" means pre-read** here: processed by the app, which is what the planning input specifies.
- **Alternatives**: a titles-only map with no survey call (the model would guess a book from headings).

## R10. Cross-reference targets

- **Decision**: `ref_hint` is `§N`, a unit title, or a paragraph id (`p12`) of the current unit. A deterministic
  resolver sets `ref_unit_id` / `ref_segment_id` (a block) when stored, and tries again at read time while they
  are NULL (a unit may be confirmed later). No match means no link.
- **Return**: the focus store keeps a stack of origins; `Backspace` and a "Back" button return.

## R11. Cost and confirmation

- **Decision**: a level never loads just because it is open. With `context.auto_limit_usd = 0` (default) the
  level shows "Load (≈$x)". With a limit set, calls at or under it run without asking, after the focus has rested
  for 800 ms.
- **Prefetch** (`context.prefetch`, default off): section level for the runs of the next two sentences. It needs
  a limit above zero, obeys it, and enabling it shows a confirmation with the per-sentence estimate.
- **Bulk**: "Add notes" for a chapter's older rows uses the existing estimate and confirmation flow.
- **Estimates**: rendering output grows. `OUTPUT_FACTOR` (now 1.3) is raised to 2.0 and checked against the
  evaluation run's logged usage.

## R12. Two things called "focus"

- **Decision**: 001's "Focus mode" (hide renderings, key `f`) stays in the side-by-side view and is relabeled
  "Self-test mode" in the UI; its setting name is unchanged. The new view is `reader_layout = "focus"`.
- **Rationale**: otherwise the toolbar offers "Focus view" and "Focus mode" with opposite meanings.

## R13. Keys

| Key | Action | Where |
|---|---|---|
| `j` / `↓`, `k` / `↑` | next / previous sentence | focus view (side-by-side keeps row `j`/`k`, sentence `J`/`K`) |
| `w` | toggle focus and side-by-side | both |
| `d` | show everything at full contrast | focus view |
| `n` | notes | focus view |
| `z`, `Shift+z` | open the next wider level, close the widest open one | focus view |
| `Backspace` | return from a cross-reference | focus view |
| `Esc` | close dialog or panel, else release focus | focus view |

`w` and `d` are unused today. Order of levels: paragraph, section, book.

## R14. Dimming, motion, and controls

- **Dimming**: CSS custom properties `--dim-sentence` (default 0.55) and `--dim-paragraph` (default 0.3), set
  through the CSSOM (the CSP forbids style attributes). Other paragraphs get the paragraph opacity; inside the
  focused paragraph only the sentences outside the run get the sentence opacity, so opacities never multiply.
- **Reduced motion**: under `prefers-reduced-motion: reduce`, no opacity transitions and no smooth scrolling.
- **Actions** are built on `pointerenter` / `focusin` and removed on leave. `j`/`k` and clicks move DOM focus to
  the paragraph, so keyboard users get the same controls. The initial current row does not show them (SC-007).
  The narrow-window rule that makes `.row-menu` always visible is removed.
- **Flags** (003): the margin flag mark stays visible in side-by-side. It is a warning, not a control, and is
  toggled with `7`. In focus view the flag shows in the panel.
- **Width**: `68ch` gives more than 75 characters a line. The focus column starts near `62ch`; a UI test measures
  characters per line in both views.
