# Contract: Reading View Additions (source repair UI)

Additions to the [001 reading view](../../001-side-by-side-reader/contracts/ui-reading-view.md). The
Playwright UI tests check this behavior. Throughout, nothing here may block reading (clarified
requirement FR-016b), and controls follow the amended Principle XII (shown on hover or focus, not
permanently on every paragraph).

## Page and footnote markers are never text (FR-003, FR-020)

- The source cell's text content equals the effective block text. No page marker, `PDF p. N` string,
  footnote marker, or marginal number appears inside the text flow, including at a mid-sentence page break.
- A page break inside a paragraph is shown as a small marker in the **margin** next to the line that contains the
  break offset, with the printed page (or the labeled fallback, e.g. "PDF p. 37"). It is not selectable
  text, is skipped by copy, and does not take part in sentence-hover mapping.
- Marginal pagination appears in the margin the same way ("H. 54"), with its own muted style.
- A footnote marker is a superscript at its stored offset that links to its note; it is excluded from the
  block's text content (rendered from the `footnote_refs` list) and reachable by keyboard. An unlinked
  marker is listed in the quality report, not drawn in the text.

## Marks on corrected and uncertain spans (FR-013)

| Mark | Default | Appearance |
|---|---|---|
| Corrected (status applied, accepted, edited) | on | Thin solid underline in a muted accent, no fill. Different from the dotted term underline |
| Uncertain | on | Dashed underline plus a light tint; clearly more visible than a corrected mark; meets WCAG AA for text on tint |
| Held-for-review page | on | One small chip at the page marker in the margin: "Needs review" |

- Hovering or focusing a mark shows a small popover **"Original: wiH · AI-corrected · confident"**
  (uncertain: "Could not be fixed with confidence", plus the suggestion if there is one). The popover is a
  keyboard-reachable control, not a tooltip only.
- Mark overlay toggle: key `5` (the existing overlays use `1`–`4`). With marks off the repaired text reads
  clean; the popover and the original toggle still work from the review panel.
- `}` and `{` (Shift+`]` and Shift+`[`; plain `[` `]` already step through versions) move to the next and previous mark in the unit. `Esc` closes the popover.

## Original extraction toggle (FR-013)

- Key `o` (and a control in the unit header) shows the **original extraction** in the source column:
  `original_text` replaces `text`, and marks, footnote links, and term highlights are dimmed or hidden.
  The state persists (`view.show_original`), and the header shows "Showing original extraction" while it is on.
- Sentence hover and the rendering column keep working because sentence ids do not change.

## Quality banner (FR-001, FR-008, FR-016b)

- Documents with a **damaged** verdict show one slim banner at the top of the library entry and unit view:
  "Text quality: damaged on 14 pages. Repair damaged pages · Details". It is **dismissible and non-modal**,
  stays out of the text, and reading, rendering, and navigation work without ever touching it.
- **Unusable**: the banner says repair will not be attempted and why; no repair action is shown.
- **Details** opens the side panel: verdict, a list of the worst pages (page label, score, top reasons, "view
  original page"), and structure results (footnote markers linked, printed-page coverage).
- **Repair damaged pages** opens a confirmation in the side panel with the estimate (range, number of groups,
  cached groups, model) and "Repair" / "Cancel". One estimate and one confirmation cover all damaged pages. A
  per-page "Repair this page" appears on each listed page and uses its own estimate.
- Progress shows in the panel and as a thin progress line; the reader can keep reading while it runs. When
  groups finish, open rows update in place and the banner changes to "Repaired. 212 corrections, 9 uncertain
  spans" with "Review" (optional).

## Review panel (FR-018; optional)

- Side panel, opened from a mark, from the banner, or from a page marker's "Review corrections". It lists the
  page's corrections as rows: original and replacement side by side, kind, confidence, status, and
  **Accept · Reject · Edit** (and **Leave as is** on uncertain spans). Rows jump to their place in the text.
- **Accept all on this page** applies to *applied* corrections only. Uncertain spans and held pages are
  never changed by it.
- A **held-for-review** page lists its proposals as "Not applied: this page would change more than 15% of
  its words" with **Apply them anyway** (release-held; each proposal becomes an accepted, individually reversible correction) and **Leave the page as extracted** (no change). Nothing is applied until chosen.
- Edits are made inline with a short text field; the reader's text is labeled "Edited by you". AI-proposed
  replacements are labeled **AI-generated** (Principle II).
- Closing the panel loses nothing; every decision is stored at once.

## Rendering rows (FR-016a, FR-017)

- A stale rendering carries a quiet, always-visible cue (slightly muted rendering text) and, on hover or focus, a small **stale** chip on the row (
  like other row metadata) with "Regenerate". It stays readable and keeps sentence hover; term highlights are hidden until
  regenerated.
- The unit header shows "N renderings out of date · Regenerate" when `stale_count` is above zero (spec FR-017a). It is a single line in the header, not per-paragraph chrome, and is hidden at zero. "Regenerate" follows the 001 estimate and confirmation rules for more than one paragraph.
- A rendering whose source still has uncertain spans shows a **"covers uncertain source"** chip (hover or focus)
  listing the spans with "view". It never blocks the rendering.

## Keyboard

`o` toggle original, `5` toggle marks, `}` / `{` next/previous mark, `Enter` on a focused mark opens its review row,
`a` / `x` accept / reject the focused correction in the review panel. All repair functions work by keyboard alone
(Principle XII).
