# Contract: Focus view (UI)

Observable behavior, checked by the Playwright tests. Extends
[001's reading view](../../001-side-by-side-reader/contracts/ui-reading-view.md) and
[003's additions](../../003-rendering-quality/contracts/ui-checks.md). All text is set with `textContent`.

## Layout

- Default layout of a unit. Source column only (headings and list-like sentences included), with page markers and
  002's correction marks. A panel column to its right; neither covers the other at 1366×768.
- `w` or the toolbar toggle switches to side-by-side at the same sentence, and back.
- Opening a glossary entry, page image, or check results shows the existing side panel in place of the focus
  panel; closing it brings the focus panel back.

## Focus and dimming

- First sentence focused on open (or the saved position). Click, `j`/`k`, arrows move it, across paragraphs.
- The covered run is at full contrast, the active sentence marked within it; other sentences of the paragraph and
  other paragraphs are dimmed by the two adjustable levels (Settings and toolbar).
- `d` shows everything at full contrast until pressed again. `Esc` releases focus: no dimming, panel closed; a
  click or `j` focuses again.
- A focused sentence taller than the window scrolls into view from its start.

## Panel, top to bottom

1. **Rendering** of the run, labeled "Plain-English rendering — AI-generated". Failed: the reason and Retry.
   Flagged: the flag wording. Stale: the existing out-of-date line. Not rendered: the offer to render.
2. **Notes** (`n`): kind, text, "Interpretation · AI-generated", "disputed" when set. Hover or keyboard focus
   highlights the words in the source. A cross-reference with a target is a button; "Back" / `Backspace` returns.
   No notes: nothing at all. Older rendering: one line, "Add notes (regenerate)".
3. **Context**: *In this paragraph*, *In this section*, *In the book*, collapsed by default. Each expanded level
   carries the interpretation label and the source sentence it is anchored to (its id and first words). *In the
   book* lists the units drawn on. An uncached level shows "Load (≈$x)", then a loading state.

Interpretive blocks are visually distinct from the rendering block (not by color alone).

## Controls on hover or focus (every view)

- Row actions, version arrows, "view original page", and the background marker exist in the DOM only while their
  paragraph is hovered or holds keyboard focus. All are reachable by `Tab`.
- Version arrows do not appear for a single version.
- The move line appears once per paragraph, above its first part.

## Keyboard and motion

Keys as in [research R13](../research.md#r13-keys), listed in the `?` dialog. With
`prefers-reduced-motion: reduce`, no transitions and no smooth scrolling.
