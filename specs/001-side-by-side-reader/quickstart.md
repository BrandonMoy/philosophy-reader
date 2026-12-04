# Quickstart: Validate the Side-by-Side Reader

A run-and-check guide that shows the feature works end to end. It does not cover implementation. Contracts:
[http-api.md](contracts/http-api.md), [cli.md](contracts/cli.md),
[ui-reading-view.md](contracts/ui-reading-view.md). Entities: [data-model.md](data-model.md).

## Prerequisites

- Windows 11 with PowerShell, and [uv](https://docs.astral.sh/uv/) installed (it provides Python 3.13).
- An Anthropic API key, needed only for steps that create new renderings.
- A browser (Edge or Chrome).

## Setup (PowerShell, repository root)

```powershell
uv sync                                   # installs dependencies into .venv
uv run playwright install chromium        # once, for UI tests
uv run philreader set-key                 # hidden prompt; stored in Windows Credential Manager
uv run philreader paths                   # shows %LOCALAPPDATA%\PhilosophyReader\...
```

## 1. Offline test suite (must pass before any merge)

```powershell
uv run pytest
```

Expected: all tests pass with the network disabled. The suite covers:
- extraction (bookmarks, heading cues, page labels, running headers, footnotes, hyphenation, scan rejection),
- segmentation pitfalls (`cf.`, `i.e.`, `p. 34`, `§ 9`, ellipses, quotations),
- chunking (> 250 words → 2–4 sentence groups),
- alignment validator (coverage, cross-chunk rejection, term source strings),
- cache hashing (identical inputs → no new paid call),
- glossary precedence (user edits never overwritten),
- local-server defenses (wrong Host → 421, foreign Origin → 403, missing token → 401, no CORS headers),
- secret scrubbing (no `sk-ant-` in logs or recordings),
- paths with spaces, non-ASCII characters, and more than 260 characters,
- UI: row alignment, hover latency, keyboard map, focus mode, overlay toggles, contrast.

## 2. Pasted text, end to end (US1, US2, US4, US5)

1. `uv run philreader` opens the browser.
2. Import → *Paste text*. Paste a public-domain chapter, for example a section of Kant's *Critique of
   Pure Reason* (Meiklejohn translation) from Project Gutenberg, with blank lines between paragraphs.
3. Open the unit → **Render**. An estimate appears (range, chunk count, cached count). Confirm it.
4. Check:
   - the first row starts streaming within 60 s (SC-010), and completed rows can be read while others stream;
   - every source paragraph sits level with its rendering, and scrolling never misaligns them (SC-001);
   - each row has a one-line role note, and the rendering header reads "AI-generated";
   - hovering a rendered sentence highlights its source sentence(s), and the reverse works too (SC-002);
   - a term used several times is underlined everywhere. Clicking it opens the panel and highlights
     the exact source string (SC-004);
   - edit that term's gloss in the panel, then regenerate a later row. The edited form is used.
5. On one row: regenerate with "Simpler", then with a custom hint; step through `[`/`]`; edit one
   sentence (`e`); copy (`c`) and paste somewhere to see the AI-generated note. All versions remain.
6. Press `f` (focus mode): renderings are hidden. `Space` reveals only the current row.
7. Drive steps 4–6 with the keyboard only (`j`/`k`, `r`, `g`, `Esc`, `+`/`-`) (SC-006).

## 3. PDF import and pages (US3, US6)

1. Import a public-domain PDF **with bookmarks**. Proposed boundaries follow the bookmarks and are
   shown on thumbnails. Move one boundary, add one, remove one, and confirm. The units match exactly.
2. Import a PDF **without bookmarks**. The proposal comes from heading cues and is marked as inferred.
3. Import a scanned PDF with no text layer. You see the "no extractable text" message, and nothing is created.
4. In a rendered unit, the margin shows printed page numbers. A paragraph that crosses a page break shows
   the marker mid-paragraph. "View original page" shows the page image in the side panel without
   moving the reading position.

Test fixtures generate suitable PDFs. To try them by hand, run
`uv run python -m tests.fixtures.make_pdfs <output-folder>`.

## 4. Cost, cache, offline (SC-008, SC-009)

1. Render the same unit again with nothing changed. The estimate shows every chunk as cached, and
   `GET /api/calls` (or Settings → Call log) shows only zero-cost cache hits.
2. Disconnect from the network and restart the app. The rendered unit opens and is fully readable.
   Regenerate reports "needs an internet connection".
3. Close the app in the middle of a render, then restart. Completed rows remain, and **Resume** renders only the rest.

## 5. Evaluation (live, explicit; required for prompt or profile changes)

```powershell
uv run philreader eval seed               # once: creates the seeded-flaw set in eval/seeded/
uv run philreader eval --profile philosophy
```

Expected: a cost estimate and confirmation (roughly $14–26 for a first full run with the Sonnet renderer;
`eval seed` adds about $4–8 once; cached items are free later), then
`eval/results/<date>-philosophy-<version>.json` and `.md` containing:
- **judge gates**: each judge catches ≥ 90% of seeded flaws overall and ≥ 80% of each flaw type. If not, the
  run is marked judge-invalid and its score is not trusted;
- **fidelity score**: ≥ 95% of passages clean by both judges (SC-003);
- **flagged passages**: judge disagreements and passages where the deterministic cue check fired.
  Reviewing them is optional.

No manual grading is required.

## 6. Security spot checks

```powershell
# From PowerShell while the app runs (expect 401: no token)
Invoke-WebRequest http://127.0.0.1:8765/api/documents -SkipHttpErrorCheck | Select-Object StatusCode
# Wrong Host header (expect 421)
Invoke-WebRequest http://127.0.0.1:8765/api/documents -Headers @{Host='evil.example'} -SkipHttpErrorCheck | Select-Object StatusCode
```

(`-SkipHttpErrorCheck` needs PowerShell 7. In Windows PowerShell 5.1, wrap the call in `try/catch` and read
`$_.Exception.Response.StatusCode`.)

Also confirm that `netstat -ano | findstr 8765` shows the app listening on `127.0.0.1` only.
