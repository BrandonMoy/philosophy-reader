# Contract: Reading View (UI)

This is the observable behavior of the reading view, which the Playwright UI tests check. The keyboard map is in
[research.md R16](../research.md#r16-keyboard-map-fr-033-principle-xii).

> **Additions in feature 003** (flags, glosses, reading marks, check results, keys `6` `7` `i`): see
> [specs/003-rendering-quality/contracts/ui-checks.md](../../003-rendering-quality/contracts/ui-checks.md).
>
> **Changed by feature 004**: this view is now the side-by-side layout (`w`); a focus view is the default. See
> [specs/004-sentence-focus-view/contracts/ui-focus-view.md](../../004-sentence-focus-view/contracts/ui-focus-view.md).

## Layout

- One grid per reading unit with three columns: **margin** (page markers, row menu), **source**, and
  **rendering**. Each chunk is one grid row, and both cells start at the same y. The shorter cell is
  padded by the grid (FR-021, SC-001). The page has one scroll container, so the columns cannot scroll
  independently.
- The text measure is ~65–72 characters per column at the default size. Line height is 1.55, with serif
  body text. The source column is always present. No mode removes it or replaces it with the
  rendering (FR-022).
- The rendering column header says **"Plain-English rendering — AI-generated"**. Copied text carries
  the same note (FR-013).
- Rows of a split paragraph share a left bracket in the margin and show "¶ continues" cues.
- Role note: one line in small, muted type above the rendering cell (toggle `4`).
- Page marker: the printed page (e.g. "p. 134") at the offset where the page begins, with a "view
  original page" button. The page image opens in the side panel and the reading position does not
  move. When `page_numbering = file_index`, markers read "PDF p. 37" and the unit header
  explains the fallback (US6-4).

## Overlays (each toggleable, state persisted in settings: FR-028)

| Overlay | Default | Appearance |
|---|---|---|
| Term underlines (`1`) | on | 1px dotted underline in muted color; no background fill |
| Hover highlight (`2`) | on | Counterpart sentences get a subtle tinted background (AA contrast kept) |
| Background markers (`3`) | on | Small "ⓘ" in the margin of flagged rows only |
| Role notes (`4`) | on | As above |

## Side panel (right)

- Opens for a glossary entry (term, gloss, origin badge "AI-suggested" or "Edited by you",
  occurrences with page numbers, and an edit form), a background note (labeled **"AI-generated
  background"**, visually distinct from renderings), or an original page image.
- Opening a term occurrence highlights its exact source string in the source column and scrolls it
  into view if needed (FR-016).
- `Esc` closes it.

## Row menu

Regenerate (presets + custom hint), regenerate sentence, version arrows "‹ 2/3 ›", edit, copy,
and a status chip: `pending` (grey), `streaming` (animated, partial text in italic "not yet checked"
style), `failed` (reason + Retry), `edited` badge on user versions.

## Focus mode

With focus mode on, every rendering cell shows a "Reveal (Space)" placeholder of the same width. The row
layout stays the same. Revealing one row reveals only that row and its role note. Turning focus mode off shows all renderings
again (US5).

**Optional self-check** (off by default; Settings): in focus mode the placeholder asks "Got the main
claim? 1 yes · 2 partly · 3 no" before revealing, and the same question again after. While that
prompt is showing, `1`–`3` answer it instead of toggling overlays. Skipping with `Space` reveals without
recording anything.

## Sentence view

Each source sentence is shown on its own sub-row with the rendered sentences that cover it, using the
stored alignment. A rendered sentence that covers several source sentences appears once, at its
first covered source sentence, with a bracket spanning the rest. This view makes no network request
(FR-025).

## Accessibility

- All text and background color pairs meet ≥ 4.5:1 (light and dark themes).
- Font size goes from 14 to 28 px in 1 px steps (`+`/`-`/`0`) and is persisted.
- Focus is always visible (the current row gets an outline). The row menu and side panel are reachable by `Tab`.
