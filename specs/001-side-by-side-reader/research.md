# Research: Side-by-Side Reader

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-12-02

Each item records the decision, why it was chosen, and the alternatives considered. Together they
resolve every "NEEDS CLARIFICATION" item in the plan's Technical Context.

---

## R1. Language and runtime

- **Decision**: Python 3.13 managed by **uv** (already installed on the machine with CPython
  3.13.5). One `pyproject.toml`; every project command is `uv run …`, which works natively in
  PowerShell and cmd.
- **Rationale**: The hardest deterministic parts of the work are PDF extraction, layout heuristics, and text
  segmentation, and Python has the strongest PDF tooling for them (R3). The official Anthropic SDK is
  first-class in Python. uv gives one-command setup and reproducible locks on Windows without WSL
  (Principle XIII). Node.js is not installed, and the UI needs no build step (R6), so a single language
  keeps the toolchain to one install.
- **Alternatives considered**: TypeScript/Node (good for the UI, weaker for PDF layout analysis, and
  a second toolchain); Rust/Tauri (a desktop shell would break the constitution's "used through the
  user's own browser" form and adds a heavy toolchain); .NET (fine on Windows, thinner PDF/NLP
  ecosystem).

## R2. Web server and process model

- **Decision**: **FastAPI on uvicorn**, one process, bound to `127.0.0.1` on a configurable port
  (default 8765). Started by `uv run philreader` (alias of `philreader serve`), which also opens the
  browser. Model calls run as `asyncio` tasks inside the same event loop, with a bounded
  concurrency of 4 per reading unit. There is no separate worker process.
- **Rationale**: Principle VIII requires one process and one command. The constitution counts
  async in-process tasks as "background workers", so they are justified in Complexity Tracking.
  They are needed because chapter rendering streams many paragraphs while the user keeps reading
  (SC-010).
- **Alternatives considered**: Starlette alone (lighter, but FastAPI's pydantic request validation is
  worth the small extra weight); a job queue such as Celery/RQ (needs extra infrastructure, so it
  violates VIII); synchronous rendering (blocks reading and fails SC-010).

## R3. PDF extraction

- **Decision**: **PyMuPDF** (`pymupdf`) for text with span-level font size/flags and
  coordinates (`page.get_text("dict")`), the outline/bookmarks (`doc.get_toc()`), printed page
  labels (`page.get_label()`), and page rendering to PNG for thumbnails and "view original page"
  (`page.get_pixmap`). The extractor's version is our own `EXTRACTOR_VERSION` constant plus the
  PyMuPDF version, both recorded in the extraction record (Principle IV).
- **Rationale**: This one library covers every PDF need in the spec: bookmarks for FR-003, font
  sizes for heading cues, page labels for FR-006, and page images for FR-024. It is fast, and it
  runs natively on Windows wheels.
- **License note**: PyMuPDF is AGPL-3.0. That is acceptable for a personal, locally run, undistributed
  tool. If the app is ever distributed, revisit it (pypdfium2 is the fallback).
- **Alternatives considered**: pypdfium2 (permissive license with good rendering, but weaker
  font/outline access); pdfplumber/pdfminer.six (good layout detail, slow, and no rendering);
  Poppler CLI tools (an external binary, awkward on Windows).

### R3a. Cleanup rules (deterministic, test-first)

- **Running headers/footers and page numbers**: a line is classified as a running element when it
  sits in the top or bottom 8% of the page and its text, with digits normalized, repeats on at least
  30% of the pages in a 10-page window, or when it is a lone number/roman numeral in that band.
  Removed elements are kept in the extraction record with page and bounding box (nothing is lost, and
  the classification can be reproduced).
- **Footnotes**: spans below a horizontal rule, or in the bottom band with a font size at least 1.5
  pt smaller than the page's body text, that start with a marker (digit, `*`, `†`). They become
  separate blocks of kind `note`, placed at the end of their reading unit. They are never merged
  into body paragraphs, and they are still source text, so they are chunked and rendered like
  other blocks (Principle III completeness).
- **Paragraph detection**: a new block starts at first-line indentation, a vertical gap larger
  than 1.4 × the median line gap, or a change in font size. Paragraphs that continue across a page
  break are joined when the page ends without terminal punctuation and the next body line is not
  indented.
- **Hyphenation**: a line-final `-` followed by a lowercase start is joined unless the hyphenated
  form appears elsewhere in the document (in that case the hyphen is kept). Every join decision is
  logged in the extraction record. Only line-break hyphens are touched, and the author's words are
  never changed.
- **Two-page spreads** (extractor 1.1.0): a sheet holds two book pages side by side when it is
  landscape (width ≥ 1.1 × height), has an empty vertical band at least 2% of the width somewhere in
  the middle 40–60% that at most 1 line in 100 crosses, has text on both sides (≥ 3 lines and ≥ 10%
  of the characters each), and repeats a page number or header in both corners (top/bottom 10%).
  Once one sheet is confirmed, other landscape sheets within 2% of its size whose text stays clear
  of its gutter are split too (chapter openings, half-empty sheets). Sheets with only some of
  these signals are read as single pages and listed in a `spread_uncertain` warning. The halves are
  read as separate logical pages (left, then right); `page_index` stays the file page index and
  the block style records `half`. Running elements, footnotes, margins and indents are computed
  per half, and repeats are counted per sheet (the two copies on one sheet count once). Hyphens
  and paragraphs join only between consecutive lines of the reading order, so across halves only
  at the end of the left half.
- **OCR scans**: lone numbers outside the text column (another edition's pagination in the margin)
  are removed as `margin_number`, and lines of one or two punctuation specks as `ocr_noise`; both
  are recorded like running elements. Without a rule, footnotes are the trailing block of small
  type (≥ 0.8 pt below body; a damaged marker line between two small lines counts) that starts
  below the top quarter and contains a marker; OCR look-alikes (`l`, `Z`, `S`, `s`, `~`) start a
  note only on an indented line. A first note without a marker continues the previous page's last
  note. Lines on the same baseline are one printed line, and a type-size change under 1.5 pt
  starts a block only when the next line keeps the new size.
- **No text layer**: if fewer than 20 extractable characters per page are found on more than 80% of
  pages, import stops with "This PDF has no extractable text (it may be a scan)", per US3-5.

### R3b. Printed page numbers

- **Decision**: (1) use PDF page labels when they are defined; (2) otherwise infer them from the
  removed running elements: find a numeric (arabic or roman) token whose value increases by 1 per
  page with a constant offset across at least 5 consecutive pages, and extend that mapping;
  (3) otherwise fall back to the file's 1-based page index and set `page_numbering = "file_index"`,
  which the UI announces (US6-4).

## R4. Chapter-boundary proposal

- **Decision**: (1) **Bookmarks**: take the outline level that yields between 3 and 60 entries with
  median spacing of at least 3 pages, preferring the shallowest such level. Each entry gives
  page + title, plus the y-position when the destination provides one. (2) **Heading cues**: in the
  absence of usable bookmarks, score lines by font-size z-score against body text, bold flag, top-of-page
  position, preceding whitespace, and regexes (`^§\s*\d+`, `^(Chapter|CHAPTER|Part|Book|Section)\s+[\dIVXLC]+`,
  roman-numeral-only lines). Lines above the threshold become proposals with `inferred = true`.
  (3) The proposal is **always** shown on thumbnails and must be confirmed (FR-003). Confirmed
  boundaries snap to block starts, so a boundary never splits a paragraph.
- **Rationale**: This matches the order of preference in the spec. Snapping to blocks keeps chunks
  inside a single reading unit.
- **Alternatives considered**: asking the model to find chapters (costly, nondeterministic, and it
  would send the whole book before the user agrees); the TOC page text (unreliable to parse).

## R5. Sentence segmentation and chunking

- **Decision**: a **project-owned rule-based segmenter** (`segment/sentences.py`) that
  returns code-point spans into the immutable paragraph text. Rules: a break after `.`, `?`, `!`
  (optionally followed by closing quotes/brackets) when the next character is whitespace and the
  following token starts with an uppercase letter, digit, or opening quote. No break after known abbreviations
  (`cf.`, `i.e.`, `e.g.`, `viz.`, `p.`, `pp.`, `vol.`, `ch.`, `ed.`, `trans.`, `Mr.`, `St.`,
  single capital initials, and others, in a data file), after `§`-number constructs, inside
  `...`/`…` ellipses unless an uppercase start follows a closing quote, or inside parentheses and
  brackets. Abbreviation lists are profile data (Principle IX).
- **Chunking** (FR-005): a paragraph of 250 words or fewer is one chunk. A longer paragraph is split
  greedily at sentence boundaries into groups of 2–4 sentences, targeting 90–180 words, and the
  last group is merged backward if it would hold a single sentence. Deterministic; no user
  choice.
- **Short paragraphs**: neighbouring chunks under 40 words (up to 5 of them, totalling under 300
  words) are sent in **one request** but stay separate chunks and rows.
- **Three separate units** (from the owner's chunking guidance): the *reading* unit is the chapter
  or §, the *translation* unit is the paragraph, and the *alignment* unit is the sentence. The
  paragraph is the translation unit because single sentences lose their referents ("the former",
  "this relation"), while a whole chapter at once makes alignment, regeneration, and quality control
  unmanageable. Sentence alignment comes back with each paragraph's rendering, so sentence view and
  hover highlighting cost nothing extra.
- **Rationale**: Traceability needs exact, stable offsets, and the pitfalls named in the spec (`§ 9`,
  `cf.`, ellipses, quotations) need explicit rules that are tested first.
- **Alternatives considered**: pysbd (good rules, but known span-offset quirks and no profile
  hook); spaCy/NLTK punkt (heavy models, statistical, and not tuned for philosophical prose).

## R6. Front end

- **Decision**: **No build step.** Vanilla ES modules, CSS, and HTML in `src/philreader/static/`,
  served by the app. Fonts are vendored (Source Serif 4 for text and Source Sans 3 for UI; both
  OFL, WOFF2 files committed). Paired rows use **one CSS grid per reading unit**
  (`grid-template-columns: margin source rendering`), with each row's two cells in the same grid row.
  Top alignment and blank padding of the shorter side therefore come from the grid itself, and the
  columns cannot scroll independently (FR-021, SC-001).
- **Hover highlighting**: when the view loads, the client builds `sourceSentence → [renderedSentence]` and
  the inverse map from the alignment payload. Hover toggles a class on the precomputed element
  lists, so no DOM search happens during hover (meets the 100 ms target of SC-002).
- **Untrusted text**: all source and model text is inserted with `textContent` or `Text` nodes;
  `innerHTML` is never used with data. Content-Security-Policy: `default-src 'self'; img-src 'self'
  blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'`
  (Principle XIV, and VI's "no outside resources").
- **Alternatives considered**: React/Svelte with a bundler (needs Node and a build pipeline the
  reading UI doesn't need); HTMX (server-rendered fragments fit poorly with client-side hover maps
  and streaming).

## R7. Storage

- **Decision**: **SQLite** through the Python standard library `sqlite3`, WAL mode, foreign
  keys on, numbered SQL migration files. Database and blobs live in
  `%LOCALAPPDATA%\PhilosophyReader\` (resolved with `platformdirs`): `app.db`,
  `originals\<sha256>.pdf`, `pages\<doc>\<index>-<dpi>.png` (a page-image cache that can be regenerated).
  Paths are handled with `pathlib`. Long paths are supported by using the `\\?\` prefix in the
  one helper that opens files under the data directory when the path is longer than 240 characters.
- **Rationale**: Principle VIII requires one embedded, file-based database. Append-only tables are
  simple in SQL. Nothing is stored in the repository.
- **Alternatives considered**: an ORM such as SQLAlchemy (more weight than a fixed schema of about 20
  tables needs); DuckDB (built for analytics, not transactional writes).

## R8. Model provider, model, and request shape

- **Decision**: the **Anthropic Python SDK** (`anthropic`), using the async client and streaming.
  - **Model**: the profile names a model **family** (default `opus`), not a version. The app
    resolves the family to its newest model at startup (R8a), so a retired model never needs a code or
    profile change. The model that was actually used is recorded on every output.
  - **Why Opus by default**: the product's core requirement is fidelity. A misstated claim or a dropped
    hedge is worse than no rendering (Principle I), and continental philosophy is hard text. The
    most capable general model is the safer starting point. Sonnet costs about half as much, and Haiku
    far less. Whether either holds the SC-003 bar (≥ 95% clean) is a question for the evaluation set,
    and the owner then decides. Changing `family` in the profile is the only edit needed.
    **Owner decision (2026-12-03): the profile now uses `family = "sonnet"`**, to be confirmed by the
    first evaluation run. Estimated cost of a 20-page chapter (~15k tokens, ~40 chunks, chapter prefix
    cached), from the app's own estimator (±30%): Sonnet 5.5 about $0.80–1.45 (a 20-chapter book about
    $16–29); Opus 5.5 about $1.55–2.90 (a book about $31–58). These are estimates to be checked against
    the call log.
  - **Thinking/effort**: adaptive thinking (Opus 5.5 can't disable it). Profile defaults are
    `effort: "medium"` for rendering and `effort: "low"` for the pre-read, so the first row appears
    quickly (SC-010). They are tuned through the evaluation set, not guessed.
  - **Structured output**: `output_config.format` with JSON Schemas
    ([contracts/rendering-output.schema.json](contracts/rendering-output.schema.json),
    [contracts/preread-output.schema.json](contracts/preread-output.schema.json)). Alignment comes back
    as structured data (spec Assumptions) and is then validated by our own code (R10).
  - **Refusal fallback**: the server-side fallback beta (`server-side-fallback-2026-07-01`,
    `fallbacks: "default"`) is enabled. The model that actually served the request is recorded in
    provenance. Responses with `stop_reason == "refusal"` or `"max_tokens"` become a failed status
    with a plain-language reason (FR-032).
  - **Errors**: retryable errors (429, 5xx, connection) use the SDK's built-in retries (2). After that, the
    chunk is marked failed with a reason. 400 and 401 errors surface at once ("API key rejected — run
    `philreader set-key`").
- **Flat-rate access path (Principle VII)**: no subscription-based access path is available that
  the provider's terms permit for a third-party local application, so v1 uses metered API credits. The provider
  client sits behind one `ModelClient` protocol, so a permitted path can be added later without
  changing the rendering code.
- **Alternatives considered**: the Message Batches API (half price, but asynchronous for minutes to hours, which
  fails SC-010; kept as a possible future "render whole book overnight" option); a cheaper model by
  default (a cost/quality decision for the owner, informed by evaluation data; the profile makes it a
  one-line change).

## R8a. Model resolution: "newest in family"

- **Decision**: at startup, and then once every 24 hours, the server calls the provider's Models API
  (`client.models.list()`) and picks, among ids matching `^claude-<family>-\d+(-\d+)*$` (this skips
  dated snapshots and variants), the one with the latest `created_at`. The result is stored in
  settings as `resolved_model` with the time it was resolved and the previous value. A non-empty `pin`
  in the profile bypasses resolution.
- **Offline or lookup failure**: use the last stored `resolved_model`. On first run with no network, rendering is
  unavailable anyway.
- **When the resolved model changes**: the reading view shows a notice ("Now using
  claude-opus-X; renderings made earlier keep their original model"), and the call log marks the
  change. Existing renderings are not touched (Principle IV). New requests use the new id, so they
  miss the old cache entries by design (R11 hashes the resolved id).
- **Guard against breaking API changes**: request building uses only features that are stable
  across current generations (adaptive thinking, `output_config.effort`, `output_config.format`,
  streaming, no prefill, no forced `tool_choice`). If the new model rejects a request with a
  `400 invalid_request_error`, the app retries once on the previous resolved model, marks the new
  model "incompatible" in settings, and shows the error in the call log. Rendering keeps working until
  the request builder is updated.
- **Relation to Principle X**: a model change alters output quality as much as a prompt edit does, but
  it happens without a code change, so the merge gate cannot catch it. When the resolved model changes,
  the notice also suggests running `philreader eval`. The eval results file records the
  resolved model, so quality can be compared across model generations.
- **Alternatives considered**: hard-coding a versioned id (breaks when the model is retired, as the
  user pointed out); a provider-side `-latest` alias (none is documented for the current generations,
  and relying on one would hide which model produced an output, while provenance needs the concrete id).

## R9. Prompt structure, caching, and the two passes

- **Pass 1, pre-read (per reading unit)**: system = profile pre-read instructions (frozen file).
  User content = chapter text with stable paragraph ids (`[p12]`) and sentence ids (`[s12.3]`),
  then the existing user-edited glossary entries (so the pre-read does not propose conflicting
  terms). Output (streamed) in schema order: **outline → glossary candidates → per-paragraph role
  notes and background flags**. Chunk rendering starts as soon as the outline and glossary have
  arrived, so the first row doesn't wait for every role note to be written (SC-010).
- **Pass 2, chunk rendering**: prefix order, from most stable to least:
  1. `system`: profile render instructions + baseline-reader definition (identical for every
     request of a profile version).
  2. user block A: the whole chapter text with ids + the pre-read outline. **Explicit
     `cache_control` breakpoint here** (5-minute TTL): this block is shared by every chunk in the
     chapter.
  3. user block B (volatile): the glossary entries relevant to this chunk (entries whose surface forms occur
     in the chunk or the two preceding paragraphs), the two preceding paragraphs' **source** text,
     the target chunk(s) with sentence ids, and the preset or hint if any.
- **Cache warm-up**: the first chunk request runs alone; once it returns its first token (cache
  written), the remaining chunks fan out with concurrency 4. A chapter render keeps request starts
  less than 5 minutes apart, so the 5-minute TTL stays warm and the 1-hour TTL's doubled write cost
  is not justified. A regeneration more than 5 minutes later pays one cache write.
- **Why the volatile glossary is after the breakpoint**: the user can edit the glossary in the
  middle of a chapter. Putting it after the breakpoint keeps the expensive chapter prefix cached.
- **Prompt files**: `profiles/philosophy/prompts/{preread,render,render_sentence,background}.md`,
  each with a `version:` front-matter line. The prompt version plus the profile version are recorded on
  every output (Principle X).

## R10. Alignment validation and term traceability

- **Decision**: a pure function `validate_rendering(chunk, glossary, output) → Valid | Errors`
  that enforces:
  1. every rendered sentence has non-empty text and ≥ 1 entry in `covers`;
  2. every `covers` id is a sentence of **this** chunk (no crossing chunks: FR-014, Principle III);
  3. every source sentence of the chunk is covered at least once;
  4. rendered sentence ids are unique; the rendering text is the ordered concatenation of the sentences;
  5. every term occurrence names a glossary entry, its `rendered` string occurs in the named
     rendered sentence, and its `source` string occurs **exactly** (code-point match) in the named
     source sentence. The validator resolves both to character offsets;
  6. user-edited glossary entries: if an entry's surface form occurs in the chunk, the rendering
     contains the entry's `rendered_as` form (FR-011, SC-004).
- **Failure handling**: on a first failure, one automatic output-repair request (purpose `render_repair`; not source correction) is sent with the
  validator's error list appended (recorded as its own model call). On a second failure the chunk is
  marked `failed` with a plain-language reason and a retry action. An unvalidated output is never
  stored as a rendering version. It is kept only in the call log (US4-2, edge cases).
- **Streaming display**: while a chunk streams, partial sentences parsed from the incremental JSON
  are shown in a "streaming, not yet checked" style with no hover links. They are replaced by the
  validated version, or by the failed status (spec edge case: "never displayed as if it were
  aligned").

## R11. Content-addressed cache and identical requests

- **Decision**: `request_hash = sha256(canonical_json({model_resolved, prompt_id, prompt_version,
  profile_id, profile_version, params, system, messages}))`, where canonical JSON has sorted keys,
  no whitespace, and NFC-normalized strings. The model-call log stores the raw response by hash. Before
  any call, a lookup by hash returns the stored response, so no cost is incurred (FR-035, SC-008).
- **"Regenerate" without a preset or hint** sends a `variant: n` input (n = next unused number for
  that chunk). This is a real input difference, recorded in provenance, so asking for a fresh sample is a
  new request. Repeating the same variant is served from cache.
- **Interrupted renders**: each chunk's state is persisted when it changes. On restart, chunks
  that are `pending` or `streaming` are reset to `pending` and offered for resume. Completed chunks
  are never re-requested.

## R12. Cost estimation

- **Decision**: a local estimate with no network call. Input tokens ≈ characters ÷ 3.6 (the ratio is
  refined automatically from logged actual usage, kept as a running ratio in settings). The estimate
  counts one cache write of the chapter prefix, cache reads for the remaining chunks, uncached
  volatile tokens, and expected output (≈ 1.3 × source tokens per chunk + thinking allowance from
  the profile). Prices come from `profiles/pricing.toml` (Opus 5.5: $4 input, $20 output, $0.20
  cache read, 1.25× write per MTok). The estimate is shown as a range (±30%) with the number of
  chunks already cached, which cost nothing (FR-034).
- **Confirmation**: `POST …/render/estimate` returns an `estimate_id`. The render endpoint
  requires a fresh `estimate_id` (under 10 minutes old) for any operation covering more than one chunk.
- **Alternatives considered**: the `count_tokens` endpoint (accurate, but a network round-trip
  before the user even decides; it could later be added as a refinement).

## R13. Secrets and the local-server defenses

- **API key**: stored in Windows Credential Manager through **keyring** (service
  `PhilosophyReader`, user `anthropic`). It is set with `uv run philreader set-key` (hidden prompt via
  `getpass`), and read once per client construction in the server process, which passes it to
  `AsyncAnthropic(api_key=…)`. It is never read from environment variables or files, never sent to the
  browser, and filtered out of logs by a redaction filter (`sk-ant-[\w-]+` → `[redacted]`). Tests
  assert that no recording or log contains the pattern.
- **Server defenses** (all in one ASGI middleware, tested):
  - bind `127.0.0.1` only; startup fails if configured otherwise;
  - Host allow-list: `127.0.0.1:<port>`, `localhost:<port>`, otherwise 421;
  - Origin: requests with an `Origin` header other than `http://127.0.0.1:<port>` or
    `http://localhost:<port>` get 403. Requests that change state also need an Origin or `Sec-Fetch-Site:
    same-origin`;
  - per-session token: 32 random bytes generated at startup and delivered in the **URL fragment**
    when the CLI opens the browser (`http://127.0.0.1:8765/#t=…`). The fragment never reaches the server or
    logs. JS moves it to `sessionStorage` and sends `X-PR-Token` on every `/api/*` request.
    Static assets (`/`, `/static/*`) carry no data and need no token. Page images are fetched by
    `fetch()` with the header and shown via `blob:` URLs. The streaming endpoint uses `fetch()` with a
    readable stream rather than `EventSource` (which cannot send headers);
  - no CORS middleware and no `Access-Control-Allow-*` headers; `X-Content-Type-Options: nosniff`,
    `Referrer-Policy: no-referrer`, and the CSP from R6.
- **Outbound network enumeration** (Principle VI): the server makes HTTPS calls to `api.anthropic.com`
  only, through the SDK. The browser page talks only to its own origin, which the CSP
  `connect-src 'self'` enforces. There is no telemetry, update check, or font CDN.

## R14. Testing strategy

- **Runner**: `pytest` with `pytest-asyncio`; `uv run pytest` is the default command and runs fully
  offline (Principle XI).
- **Recorded responses**: a `FakeModelClient` implements the `ModelClient` protocol and replays
  JSON recordings from `tests/fixtures/recordings/` keyed by request hash. Recordings are made with
  `philreader record` (explicit, live, scrubbed). A test asserts that no recording contains a secret
  pattern.
- **Fixtures**: public-domain texts from Project Gutenberg (e.g. Kant, *Critique of Pure Reason*,
  Meiklejohn 1855; Hegel, *Phenomenology of Mind*, Baillie 1910; Nietzsche, *Beyond Good and Evil*,
  Zimmern 1906). Fixture PDFs are **generated by a test helper with PyMuPDF**: with and without bookmarks,
  with page labels that differ from file indices, running headers, footnotes, hyphenation across lines
  and pages, a page with no text layer. File names include spaces, non-ASCII characters
  (`Phänomenologie des Geistes.pdf`), and a > 260-character path, which covers Principle XIII.
- **UI tests**: Playwright for Python against the running app with the fake client: paired-row
  alignment (bounding-box tops equal per row), hover highlight latency, keyboard map, focus mode,
  and toggles. These run offline once the browser has been installed with `uv run playwright install chromium`.
- **Evaluation** (separate, live, explicitly invoked): `uv run philreader eval`. See R15.

## R15. Evaluation set (Principles I and X)

Quality is measured with **no required manual grading**. Two model judges grade the renderings, and
a set of deliberately flawed renderings checks the judges themselves.

### R15.1 Passage set

- `eval/passages/*.json`: **about 120 public-domain passages** from several authors and translators
  (e.g. Kant/Meiklejohn, Hegel/Baillie, Nietzsche/Zimmern, Schopenhauer/Haldane–Kemp,
  Spinoza/Elwes, Fichte/Kroeger). Each passage carries the surrounding chapter text, so the two-pass
  pipeline runs as it does for real. The set is chosen to include heavy hedging, nested negations,
  long Heidegger-style paragraphs, and dense coined terms.
- **No hand annotation**: hedge and negation positions are found automatically with the profile's
  `hedge_cues.txt` and a negation list (deterministic).
- **Why about 120**: at 40 passages, two failures already move the score from 100% to 95%, so the
  threshold measures noise. At 120 passages the SC-003 bar (≥ 95%) allows up to 6 failures, and a
  difference of about 4 points between two prompt or model versions becomes visible.

### R15.2 Two judges, neither of them the rendering model

- Each rendering is graded by **two judges from different model families than the renderer**.
  This avoids a model grading its own output, which tends to be lenient. `eval/config.toml` names the
  judge families, each resolved to the newest model of its family as in R8a. With the Sonnet renderer
  they are `judges = ["opus", "haiku"]` (with an Opus renderer they would be Sonnet and Haiku). The
  runner refuses to start if a judge family matches the rendering family.
- **Rubric** (`eval/rubric.md`, versioned): pass/fail on each of *added claim, omitted claim,
  strengthened or weakened claim, dropped hedge or negation, added example/analogy/evaluation,
  glossary term replaced by an everyday word*. A fail must quote the source and rendering spans. Judges
  see the source passage, the rendering, its sentence alignment, and the glossary, never each other's verdicts.
- **Combining verdicts**: a passage is **clean** only if both judges pass every criterion. A
  disagreement counts as *not clean* (the conservative choice) and is listed as **flagged** in the
  results file. Reviewing flagged passages is optional: the report shows them side by side with both judges'
  reasons.
- **Deterministic signals** (cheap, no model): alignment validity, glossary retention, and
  hedge/negation cues present in the source sentence but absent from every rendered sentence aligned to
  it. These are reported next to the judges' verdicts and used to spot judge misses (a passage
  where the cue check fires and both judges pass it is flagged). They do not decide on their own,
  because cue matching misses rewordings such as "in a certain sense" → "in some way".

### R15.3 Seeded flaws: checking the judges without a human

- `uv run philreader eval seed` creates **seeded flaws** once and stores them in `eval/seeded/`. For about 50
  passages it takes a validated baseline rendering and asks a model for **one** localized, typed
  edit as structured output: `{type, rendered_sentence, original_span, replacement}`. The types are
  dropped hedge, dropped negation, strengthened modal ("may" → "is"), weakened claim, omitted clause,
  added claim, added example/analogy, and glossary term replaced.
- **The app applies the edit itself**, so the flaw is exactly one known change. Deterministic checks then
  confirm the change really is a flaw of its type: a dropped hedge removes a span containing a hedge cue;
  a dropped negation removes a negation token; an added example contains only inserted text; a
  term replacement removes the glossary `rendered_as` form. An edit that fails its check is thrown out.
  The correct verdict is therefore known by construction, and no one needs to label it.
- Seeded items are fixed fixtures that don't depend on the current renderer version, so every eval run
  measures the judges on the same material, and each run costs only judge calls for them.
- **Judge gates**, computed on every run:
  - **catch rate** per judge: share of seeded flaws the judge fails on the right criterion. Must be
    ≥ 90% overall and ≥ 80% for every flaw type;
  - **pair catch rate**: share caught by at least one judge (reported; expected to be higher than either judge alone).
  If a gate fails, the run is marked **judge-invalid**: its fidelity score isn't trusted, and the rubric
  prompt or judge choice has to be fixed and re-checked on the same seeded set.
- **Known limits** (recorded in the results file): seeded flaws only test failure types we thought
  to inject; judges from one provider may share blind spots; and nothing measures how often judges wrongly flag
  good renderings (that error only lowers the score, so it is the safe direction).

### R15.4 Running and recording

- `uv run philreader eval [--limit N] [--timing]`: renders the passages with the current profile (cache hits are
  free), grades with both judges, grades the seeded set, applies the judge gates, and writes
  `eval/results/<date>-<profile>-<version>.json` and `.md`. The results record the profile and prompt
  versions, the resolved renderer and judge models, the rubric version, scores, gates, flagged passages, and cost.
- **Pass criteria** for a prompt, profile, or model change (Principle X): judge gates pass **and** clean
  share ≥ 95% (SC-003). The Markdown report compares against the previous results file.
- **Rough cost per full run** (the runner's own estimate, ±30%): about $14–26 with the Sonnet renderer
  and Opus + Haiku judges (rendering ~$9, judging ~$11 for 117 passages plus 73 repair, sentence, and
  seeded items). With an Opus renderer and Sonnet + Haiku judges it would be about $16–30. One-time
  seeding (`eval seed`, 50 flaws) adds about $4–8 with the Sonnet renderer and an Opus edit generator.
  Cached items are free on later runs. `--limit` runs a quick subset. The command shows
  an estimate and asks for confirmation (Principle VII).

### R15.5 Reader comprehension (SC-007): optional self-check

SC-007 is about a human's understanding, so no judge can measure it. Instead of a separate study, an
**optional, off-by-default** self-check is built into focus mode. Before revealing a row, the reader
presses `1`/`2`/`3` (got the main claim / partly / no). After revealing it, they answer again. Both
answers are stored as SelfCheck rows ([data-model.md](data-model.md)). Settings shows the share of
"got it" before and after the rendering, which is the comparison SC-007 asks for. Turning it on is
entirely up to the reader.

- **Rationale**: the judges cover fidelity at scale. Seeded flaws give known answers for checking
  the judges. A second judge from another model family reduces both self-grading bias and single-judge
  misses. The larger set makes the 95% bar meaningful. All of it is versioned with the prompts.
- **Alternatives considered**: a single judge that is the renderer itself (lenient toward its own output, and unchecked); a
  hand-graded calibration subset (more trustworthy, but about 2 hours of manual work that the owner
  declined); reference renderings (expensive to write for philosophy, and closeness to one reference
  isn't the same as fidelity).

## R16. Keyboard map (FR-033, Principle XII)

| Key | Action |
|---|---|
| `j` / `k` | next / previous row (current row gets a focus ring) |
| `J` / `K` | next / previous sentence within the current row (sentence view and hover-equivalent highlight) |
| `Space` | reveal current row in focus mode |
| `f` | toggle focus mode |
| `r` | regenerate current row (opens preset/hint picker; `Enter` confirms) |
| `s` | regenerate current sentence |
| `[` / `]` | previous / next version of current row |
| `e` | edit current row (sentence-by-sentence editor) |
| `c` | copy current rendering (with AI-generated note) |
| `g` | open glossary entry for the first term in the current row; `g` again cycles terms |
| `b` | open background note for current row (if available) |
| `p` | view original page for the current row |
| `v` | toggle paragraph/sentence view |
| `+` / `-` / `0` | font size up / down / reset |
| `1`–`4` | toggle overlays: term underlines, hover highlight, background markers, role notes |
| `Esc` | close side panel or dialog |
| `?` | show keyboard help |

Single-letter keys are ignored while focus is in a text input. Every action is also reachable by
mouse. Contrast target: WCAG AA (4.5:1 body text) in the light and dark themes. Contrast is checked in the UI tests with
computed colors.
