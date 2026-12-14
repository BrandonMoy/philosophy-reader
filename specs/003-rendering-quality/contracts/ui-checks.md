# Reading view additions

Additions to the [001 reading view](../../001-side-by-side-reader/contracts/ui-reading-view.md). All text is set
with `textContent`.

## Glosses

- Muted, smaller text immediately after the term in the rendering cell, not selectable and not included in
  "Copy current rendering".
- Each carries an accessible label and tooltip: "AI-generated gloss", or "Your gloss" for a reader-written one.
- Toggle: key `6`, setting `overlays.glosses`, on by default. Off leaves the rendering text unchanged.
- WCAG AA contrast in both themes.

## Readings and ambiguity notes

- A word read from damaged text carries a mark (same family as 002's correction marks, and toggled by the same
  `5` key). Hover or focus shows: "Source has 'wiH'; read as 'will' · AI-inferred".
- An ambiguity note is a small muted marker after the words; hover or focus shows the note, labeled
  "AI-generated interpretation". Toggled with glosses (`6`).
- Neither changes the rendering text or the source.

## Flag

- A flagged row shows a small mark in the margin column, visible without hover, distinct in shape from 002's marks and
  the stale cue (not by colour alone).
- Hover or focus gives its wording: "Too close to source", "Missing gloss", "Term changed", "Unmarked guess", "Unverified".
- Toggle: key `7`, setting `overlays.flags`, on by default.
- A clean row shows nothing.

## Check results

- Key `i` on the current row, or the row menu item "Check results", opens the side panel: overlap with the
  threshold or the waiver reason, length ratio, missing glosses, term violations (expected and found), ordinary
  senses and not-foreign words declared, unmarked readings, entries with no gloss text, and earlier attempts. `Esc` closes. Hidden by default.

## Failing rows offer

- One line in the unit header when `failed_count` > 0: "N paragraphs failed checks · Render again". Dismissible
  for the session, non-modal, separate from 002's out-of-date line.
- "Render again" opens the existing estimate dialog; nothing is sent before confirmation.

## Glossary panel

- Each entry gains a kind choice (term, special sense, foreign word) and a "Must not be replaced by" field.

## Keyboard

`6` glosses, `7` flags, `i` check results. (`[` `]` are 001's version keys; `n` `z` are reserved by feature 004.)
