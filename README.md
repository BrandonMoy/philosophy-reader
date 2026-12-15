# Philosophy Reader

A local, single-user reading app for difficult philosophy in English translation. Import a PDF (or paste a
chapter), confirm the chapter boundaries, and read the source one sentence at a time, with a faithful,
AI-generated plain-English rendering, notes, and context beside it, or the two side by side, row by row.

- **Fidelity first.** Renderings restate the author's claims without adding, dropping, strengthening, or
  weakening anything; hedges, negations, and technical terms are kept. Every rendering carries sentence-level
  alignment that is checked by code before it is stored.
- **The source is never changed.** Extracted text is immutable; every rendering, edit, and glossary change is a
  new version. Nothing derived is overwritten.
- **Traceable.** Hover a sentence to see its counterpart; click a glossary term to see the exact source string;
  every AI output records the model, prompt, profile, and inputs that produced it.
- **Local and cost-aware.** One process on `127.0.0.1`, one SQLite file. Multi-paragraph rendering needs a
  confirmed cost estimate, and identical requests are never paid for twice.

Design documents: [specs/001-side-by-side-reader/](specs/001-side-by-side-reader/) (spec, plan, research, data
model, contracts, quickstart). The focus view: [specs/004-sentence-focus-view/](specs/004-sentence-focus-view/).

## Setup (Windows 11, PowerShell, repository root)

Requires [uv](https://docs.astral.sh/uv/) (it provides Python 3.13).

```powershell
uv sync                                   # install dependencies into .venv
uv run playwright install chromium        # once, for the UI tests
uv run philreader set-key                 # hidden prompt; stores the Anthropic key in Windows Credential Manager
uv run philreader                         # start the app and open the browser
```

`uv run philreader` prints a link of the form `http://127.0.0.1:8765/#t=<token>`. The token is a per-session
secret; reopen that link if you close the tab. Rendering needs a stored API key; reading what is already rendered
does not need the network.

Other commands (see [contracts/cli.md](specs/001-side-by-side-reader/contracts/cli.md)):

| Command | What it does |
|---|---|
| `uv run philreader serve --port 8765 --no-browser` | Start without opening a browser |
| `uv run philreader paths` | Show where data is stored |
| `uv run philreader clear-key` | Remove the stored key |
| `uv run pytest` | Full offline test suite (unit, integration, Playwright UI); network is blocked |
| `uv run philreader eval [--limit N] [--timing] [--yes]` | **Live, metered** evaluation run, about $14–26 the first time (see below) |
| `uv run philreader eval --source-repair [--yes]` | **Live, metered**: score the source-repair pass on the hand-corrected cases in [eval/source_repair/](eval/source_repair/) |
| `uv run philreader eval --rendering [--case PATH] [--yes]` | **Live, metered**: score plain-English renderings of the YAML cases (see [Rendering checks](#rendering-checks-glosses-and-flags)) |
| `uv run philreader eval seed` | **Live, metered**, once: create the seeded-flaw set that checks the judges (about $4–8) |
| `uv run philreader record <scenario>` | **Live, metered**: replace a test scenario's synthetic responses with real ones |

## Data locations

Everything you import or create stays on this computer, outside the repository:

- `%LOCALAPPDATA%\PhilosophyReader\app.db` — the database (documents, renderings, glossary, call log)
- `%LOCALAPPDATA%\PhilosophyReader\originals\` — retained copies of imported PDFs
- `%LOCALAPPDATA%\PhilosophyReader\pages\` — cached page images (safe to delete; regenerated on demand)
- `%LOCALAPPDATA%\PhilosophyReader\eval\` — the evaluation's own database (its cache of model calls)

The API key lives only in Windows Credential Manager (service `PhilosophyReader`) and is never sent to the
browser or written to logs. The only outbound connection is HTTPS to `api.anthropic.com`.

## Reading

A chapter opens in the **focus view**: one column of source text with one sentence at full strength. The panel
beside it shows the plain-English rendering of the sentences it belongs to, notes on its words, and three levels
of context. Everything else is dimmed (two levels, adjustable under **Dimming** and in Settings; `d` removes it).
Click a sentence or move with `j` / `k`; `Esc` releases the focus. Your place is kept for each chapter. `w`
switches to the **side-by-side** view and back, and Settings chooses which one opens.

- **Notes** (term senses, scare quotes, ambiguities, etymology, cross-references) are AI-generated
  interpretation, labeled as such and kept apart from the rendering. Hovering or focusing a note highlights its
  words; a cross-reference can be followed and returned from (`Backspace`). Notes come with the rendering call,
  so they cost nothing extra. Paragraphs rendered before notes existed offer **Add notes**, after a cost estimate.
- **Context** has three levels, closed by default: *in this paragraph* (from the rendering, no request), *in this
  section*, and *in the book*. The last two are one model call for the focused sentences, made when you click
  **Load** (the button shows the price) and stored, so asking again is free. *In the book* draws on the chapters
  already processed; when too little is known it says so and offers to pre-read the table of contents, after an
  estimate.
- **Cost settings** (Settings, *Context levels*): a per-call limit under which an open level loads by itself once
  the focus rests (default 0: never), and prefetching the section level for the next two sentences (off by
  default; needs the limit).

The section and book levels need their prompts (`context_section.md`, `context_book.md`,
`preread_contents.md`) to be written; until then they say that the instructions are missing.

| Key | Action |
|---|---|
| `w` | focus view / side-by-side |
| `j` / `k`, `↓` / `↑` | focus view: next / previous sentence; side-by-side (`j` / `k`): next / previous row |
| `d` | focus view: full contrast on / off |
| `n` | focus view: show or hide notes |
| `z` / `Z` | focus view: open the next context level / close the widest open one |
| `Backspace` | focus view: back from a cross-reference |
| `J` / `K` | side-by-side: next / previous sentence in the row (highlights its counterpart) |
| `r` | regenerate the row (presets or a custom style hint) |
| `s` | regenerate the current sentence |
| `[` / `]` | previous / next version |
| `e` / `c` | edit the rendering / copy it with the AI-generated note |
| `g` | open the glossary entry of a term in the row (again: next term) |
| `b` / `p` | background note / original page image (side panel) |
| `f`, `Space` | side-by-side: self-test mode (renderings hidden), reveal the current row |
| `v` | side-by-side: paragraph / sentence view |
| `1`–`4` | toggle term underlines, hover highlight, background markers, role notes |
| `5` | show or hide the correction marks |
| `o` | show the original extraction instead of the repaired text |
| `6` / `7` | show or hide glosses and notes, check flags |
| `i` | check results of the current row (side panel) |
| `}` / `{` | next / previous correction in the unit (`Enter` opens it for review) |
| `a` / `x` | in the review panel: accept / reject the highlighted correction |
| `+` `-` `0` | text size |
| `Esc`, `?` | close panel or dialog (then release the focus), keyboard help |

## Damaged scans: quality, repair, review

On import the app scores each page's text layer locally (no model call) and shows a slim banner when a document is
damaged. **Repair** is optional: it shows a cost estimate first, then sends only the damaged pages' text (never
page images) and records every correction as `original → replacement` with a confidence level. Confident fixes
apply right away and are underlined; spans it cannot fix with confidence are left as they are and marked with a
dashed underline. The stored original text is never changed: press `o` to see it, hover a mark to see what it was,
and press `Enter` on a mark to accept, reject, edit, or leave it. Your decisions are kept if repair is run again.
Renderings are made from the repaired text; if a correction changes after a rendering was made, the row shows an
**out of date** chip and the header offers to regenerate. Printed page numbers (read from the running footers, even
when OCR-damaged) and marginal pagination such as "H. 54" appear in the margin.

## Rendering checks, glosses, and flags

Every new rendering is checked on this computer, with no extra model call: whether it copies too much of the
source's wording, whether each glossary term and foreign word is glossed, whether a term was swapped for a
neighbouring one (phenomenal for phenomenological, "Being" for "being"), and whether a word read from damaged text
was reported. A rendering that fails is retried once with the failures listed; if the retry still fails, the row is
shown with a small diamond in the margin. Both versions are kept (`[` / `]`). Estimates include this possible retry.

- **Glosses** appear in grey after the word, once per paragraph. They are not part of the text: copying a rendering
  leaves them out, and `6` hides them. Set a glossary entry's kind to *special sense* (an ordinary word the author
  also uses technically) or *foreign word*, and list words that must never replace it.
- **Readings** of damaged words are underlined (hover to see what the source has; `5` hides the line). A small `?`
  marks an AI-generated note on an ambiguity.
- **Check results** (`i`) show the overlap, length, and each failure for a row. The overlap limit (0.70) is the
  setting `checks_overlap_threshold`.
- Chapters rendered before these checks are checked when opened; the header then offers to render only the failing
  paragraphs again, after a cost estimate.

`uv run philreader eval --rendering` renders the YAML cases in [eval/rendering_cases/](eval/rendering_cases/) and in
the git-ignored `tests/fixtures/local/eval/`, and writes ids and numbers only to `eval/results/rendering/`.

## Profiles, prompts, and the change procedure

**Cost.** The profile renders with Sonnet (`family = "sonnet"` in `profile.toml`). A 20-page chapter costs
about $0.80–1.45 (Opus would be about twice that). The app shows an estimate before every multi-paragraph
render, and re-rendering unchanged text is free.

Everything specific to philosophy lives in [profiles/philosophy/](profiles/philosophy/): `profile.toml` (model
family, effort, chunking, presets, reader baseline), the prompt files in `prompts/`, and the segmenter's
abbreviation list and evaluation cue lists. The code never branches on genre.

Prompts are code (Principle X). To change a prompt or the profile:

1. Edit it and bump `version` in `profile.toml` (and the prompt's front matter).
2. Run `uv run philreader eval --profile philosophy` (live; shows an estimate and asks before spending).
3. Commit the new `eval/results/<date>-philosophy-<version>.{json,md}` in the same change. A change is accepted
   only if both judges pass their gates on the seeded flaws (≥ 90 % overall, ≥ 80 % per flaw type) and at least
   95 % of renderings are clean by both judges, for initial, sentence-regenerated, and repaired renderings alike.

The evaluation set ([eval/](eval/)) has 117 public-domain passages (Kant, Hegel, Nietzsche, Schopenhauer,
Spinoza; sources in [eval/passages/SOURCES.md](eval/passages/SOURCES.md)), a versioned judge rubric, repair
fixtures (one per validator rule), and the seeded-flaw set. Judges are two model families other than the
renderer's (Opus and Haiku while the renderer is Sonnet). No manual grading is required.

The app resolves the profile's model family to its newest model at startup and every 24 hours. When that model
changes, Settings shows a notice; run the evaluation again. Set `pin` in `profile.toml` to freeze a model.

## Tests

`uv run pytest` runs offline: a fixture blocks every non-loopback connection. Model output comes from
hand-authored synthetic recordings in `tests/fixtures/recordings/`, replayed by request hash. After changing a
prompt or the request builders, run `uv run python -m tests.fixtures.rehash` to recompute the recording keys (a
test fails with that hint when they are stale). Fixture PDFs are generated from public-domain texts with
`uv run python -m tests.fixtures.make_pdfs <folder>`.

## License note

PDF handling uses [PyMuPDF](https://pymupdf.readthedocs.io/), which is licensed under the AGPL-3.0. That is fine
for this personal, locally run tool. Revisit it before distributing the app (pypdfium2 is the fallback). The
vendored fonts (Source Serif 4, Source Sans 3) are under the SIL Open Font License; see
`src/philreader/static/fonts/`.
