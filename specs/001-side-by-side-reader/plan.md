# Implementation Plan: Side-by-Side Reader

**Branch**: `001-side-by-side-reader` (spec directory; work currently on `main`) | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-side-by-side-reader/spec.md`

## Summary

Build the first version of Philosophy Reader. It is a local, single-user web application that imports a
PDF or pasted text, lets the reader confirm chapter boundaries on page thumbnails, and shows each
chapter as paired rows: the immutable source on the left and a faithful, AI-generated plain-English
rendering on the right.

The technical approach is a single Python process (FastAPI on uvicorn, loopback only) with SQLite
and append-only tables for all derived data. PyMuPDF handles extraction, bookmarks, page labels, and
page images. A project-owned sentence segmenter and chunker run deterministically and are developed
test-first. Rendering has two passes through the Anthropic API:

1. A streamed **pre-read** of the whole chapter produces the outline, glossary candidates, role
   notes, and background flags.
2. **Per-chunk rendering** uses a cached chapter prefix and returns structured alignment and term
   occurrences.

Every rendering is checked by a deterministic validator before it is stored. A content-addressed call log
prevents paying twice for the same request. The UI is a build-free vanilla JS/CSS page: one CSS grid per chapter keeps
the rows aligned, and hover maps are precomputed. The genre-specific behavior lives in a versioned
`philosophy` profile with prompt files and an evaluation set.

## Technical Context

**Language/Version**: Python 3.13 (uv-managed) for the server. Browser UI in plain ES2022 modules,
HTML, and CSS with no build step ([research R1, R6](research.md))

**Primary Dependencies**: FastAPI + uvicorn (HTTP), `anthropic` (model provider SDK), `pymupdf`
(PDF), `keyring` (Windows Credential Manager), `platformdirs` (data paths), `pydantic` (validation).
Dev: `pytest`, `pytest-asyncio`, `playwright`. Vendored OFL fonts (Source Serif 4, Source Sans 3)

**Storage**: SQLite (stdlib `sqlite3`, WAL) at `%LOCALAPPDATA%\PhilosophyReader\app.db`, plus retained
originals and a page-image cache that can be regenerated, in the same folder ([data-model.md](data-model.md))

**Testing**: `uv run pytest`, fully offline. Model calls are replayed from scrubbed recordings through a
`FakeModelClient`. Fixture PDFs are generated from public-domain text. UI tests use Playwright on loopback.
Live evaluation is a separate command, `uv run philreader eval` ([research R14, R15](research.md))

**Target Platform**: Windows 11 with the user's own Chromium-based browser. The app is served on `127.0.0.1`

**Project Type**: Local single-user web application (one process: server + static UI)

**Performance Goals**: hover counterpart highlight < 100 ms (SC-002). The first rendered row begins streaming
≤ 60 s after the reader confirms a chapter render, including the pre-read (SC-010). A previously rendered
20-page chapter opens in < 1 s from local storage. Row alignment stays stable while
scrolling (SC-001)

**Constraints**: offline reading of rendered content. The only outbound traffic is HTTPS to
`api.anthropic.com`. No outside resources in the UI. The API key stays server-side in Credential Manager. Every
multi-chunk metered operation needs a confirmed estimate. Identical requests are never paid
twice. WCAG AA contrast. Fully keyboard-operable

**Scale/Scope**: one user. Books of ~300–600 pages; chapters of ~5–40 pages (~20–150 chunks).
Roughly 10 screens and panels: library, import, boundary confirmation, reading view, side panel, call log, settings

All Technical Context items are resolved. No "NEEDS CLARIFICATION" items remain (see
[research.md](research.md) R1–R16).

## Constitution Check

*GATE: must pass before Phase 0 research. Re-checked after Phase 1 design (result below).*

| # | Principle | Check required by constitution | How this plan satisfies it | Status |
|---|---|---|---|---|
| I | Fidelity over Fluency | How fidelity is enforced and evaluated | Fidelity rules are written into `render.md` (FR-009) and profile presets cannot override them; user hints sit in a delimited block marked "style only" ([profile-format.md](contracts/profile-format.md)). Background is a separate entity shown only in the side panel. An evaluation set of ~120 public-domain passages is graded by two judges from model families other than the renderer, using a rubric for added, omitted, or altered claims, dropped hedges or negations, added examples, and replaced terms. Deterministic cue checks flag likely judge misses. Seeded flaws with known answers check each judge's catch rate (≥ 90% overall, ≥ 80% per flaw type) before the score is trusted. Threshold: ≥ 95% clean ([R15](research.md)) | ✅ Satisfied |
| II | Source Immutable and Authoritative | No write path to source; source always visible; AI labels | Document, Block, SourceSentence, and Locator are immutable (no UPDATE in the repository layer; a test asserts it). The original file and its hash are retained. The grid layout always includes the source column, and focus mode hides only renderings. Labels: rendering column header, copy text, background panel, glossary origin badges, role-note styling ([ui-reading-view.md](contracts/ui-reading-view.md)) | ✅ Satisfied |
| III | Traceability | Alignment structure + provenance per AI output; validator with failure handling | Alignment table (many-to-many within a chunk). Chunks are contiguous and complete, in source order. TermOccurrence stores exact source offsets. ModelCall provenance (model requested/served, prompt and profile versions, params, input hashes) is linked from every AI output. A deterministic validator with one repair attempt then `failed` status means no unvalidated rendering is ever stored ([R10](research.md), [data-model.md](data-model.md)) | ✅ Satisfied |
| IV | Nothing Derived Is Destroyed | Append-only versions; extractor version + file hash | RenderingVersion, GlossaryEntryVersion (with tombstones), PrereadVersion, BoundarySet, BackgroundNote, and ModelCall are append-only. `shown_version_id` is only a selection pointer. ExtractionRecord records the extractor version and removed elements, and the original is retained | ✅ Satisfied |
| V | Terms Are First-Class | Glossary entity with provenance, precedence, supply to rendering | GlossaryEntry plus versions with an `ai`/`user` origin. Precedence rules 1–4 in [data-model.md](data-model.md) mean the pre-read cannot add a version over a user version or a user tombstone. Relevant active entries go into each chunk request after the cache breakpoint, and the validator enforces user-edited `rendered_as` forms | ✅ Satisfied |
| VI | Local-First and Private | Enumerate all outbound calls (server and browser); ignore rules; fixture provenance | Outbound: server → `api.anthropic.com` (HTTPS, via SDK) only. Browser → own origin only, enforced by CSP `connect-src 'self'`. No telemetry or update checks, and fonts are vendored. User data lives in `%LOCALAPPDATA%`, outside the repository. `.gitignore` also excludes `*.db`, `*.pdf` outside `tests/fixtures`, and `.env`. Fixtures and eval passages are public-domain only (Gutenberg sources listed in [R14](research.md)). The default test run blocks non-loopback sockets | ✅ Satisfied |
| VII | Cost-Aware by Design | Estimate, confirmation gate, content-addressed cache key, call log | Local estimate with a range and a cached-chunk count, and a required `estimate_id` for multi-chunk jobs ([R12](research.md), [http-api.md](contracts/http-api.md)). `request_hash` cache ([R11](research.md)). Every call is logged with usage and estimated cost. Prompt caching of the chapter prefix ([R9](research.md)). Flat-rate path: none permitted for this kind of app was identified, so metered credits are used behind a replaceable `ModelClient` ([R8](research.md)) | ✅ Satisfied |
| VIII | Simplicity | Processes and storage listed; extras justified | **Processes**: 1 (uvicorn app). **Storage**: 1 SQLite file plus plain files (originals, page-image cache). In-process async render tasks are justified in Complexity Tracking | ✅ Satisfied (1 justified item) |
| IX | General Core, Specific Profiles | No genre-specific core entities; behavior from profile data | The core model is generic (Document → ReadingUnit hierarchy → Block → Chunk → Sentence, plus a Locator with a `scheme`). Philosophy-specific prompts, presets, baseline reader, abbreviations, and hedge cues are profile files. No scripture, drama, or foreign-language features are built | ✅ Satisfied |
| X | Prompts Are Code | Prompt and profile locations, eval set, results location | `profiles/philosophy/` (versioned front matter), `eval/passages/` (public domain), `eval/results/` committed with every prompt or profile change ([profile-format.md](contracts/profile-format.md)) | ✅ Satisfied |
| XI | Test-First for Deterministic Logic | Tasks put tests first for extraction, segmentation, alignment validation, term matching, caching; offline test command | The tasks phase will put failing tests before the implementation of `ingest/`, `segment/`, `render/alignment.py`, `render/terms.py`, `render/cache.py`, and the deterministic evaluation logic (`evaluation/signals.py`, the seeded-flaw checks in `evaluation/seed.py`, and the verdict merge and gates in `evaluation/judges.py`). `FakeModelClient` plus recordings; `uv run pytest` is offline with a socket guard; `eval` and `record` are separate live commands | ✅ Satisfied (enforced in tasks) |
| XII | Reading Comes First | Key bindings, size control, contrast target, overlay toggles | Keyboard map [R16](research.md); font size 14–28 px; WCAG AA in light and dark themes, checked in UI tests; toggles `1`–`4` for term underlines, hover highlight, background markers, and role notes ([ui-reading-view.md](contracts/ui-reading-view.md)) | ✅ Satisfied |
| XIII | Windows-Native | Native script mechanism; tests with spaces, non-ASCII, long paths | All commands are `uv run …` entry points (no shell scripts). `pathlib` plus a long-path helper. Fixtures named with spaces and non-ASCII characters and stored at paths over 260 characters ([R7, R14](research.md)) | ✅ Satisfied |
| XIV | Security of Secrets and Local Interfaces | Key server-side only; bind address + protections; output sanitization | The key comes from Credential Manager into the server-side `AsyncAnthropic` only. It never reaches the browser, and a redaction filter covers logs and recordings. Bind `127.0.0.1`; Host allow-list (421); Origin check (403); per-session token delivered in the URL fragment and sent as `X-PR-Token` (401); no CORS headers; CSP; `textContent`-only rendering of untrusted text ([R13](research.md), [http-api.md](contracts/http-api.md)) | ✅ Satisfied |
| — | Workflow gates | Constitution Check, Complexity Tracking, eval results with prompt changes, offline tests, repository hygiene | This section; the Complexity Tracking table below; profile change procedure; socket-guarded test run; secret-pattern test over recordings | ✅ Satisfied |

**Pre-design gate**: PASS (no unjustified violations).

**Post-design re-check (after Phase 1)**: PASS. The data model, contracts, and quickstart introduce no new
processes, storage engines, outbound destinations, or genre-specific core fields. The only
justified item is still the in-process async render tasks.

## Project Structure

### Documentation (this feature)

```text
specs/001-side-by-side-reader/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/
│   ├── http-api.md
│   ├── cli.md
│   ├── ui-reading-view.md
│   ├── profile-format.md
│   ├── rendering-output.schema.json
│   └── preread-output.schema.json
├── checklists/requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
pyproject.toml                    # uv project; console script "philreader"
uv.lock
.gitignore                        # *.db, .env, user data, non-fixture PDFs, .venv

src/philreader/
├── __main__.py
├── cli.py                        # serve | set-key | clear-key | eval | record | paths
├── config.py                     # data dir (platformdirs), long-path helper, ports
├── secrets.py                    # keyring access + log redaction filter
├── db/
│   ├── connection.py             # sqlite3, WAL, FK on, migrations runner
│   ├── migrations/0001_init.sql
│   └── repo/                     # documents, units, chunks, renderings, glossary, calls, settings
├── ingest/
│   ├── pdf_extract.py            # PyMuPDF spans → lines → blocks
│   ├── cleanup.py                # running elements, footnotes, hyphenation (R3a)
│   ├── pagelabels.py             # printed page numbers (R3b)
│   ├── boundaries.py             # bookmarks → heading cues proposal (R4)
│   ├── text_import.py            # pasted text → blocks
│   └── pages.py                  # thumbnails / page images (cached PNG)
├── segment/
│   ├── sentences.py              # rule-based segmenter with spans (R5)
│   └── chunking.py               # 250-word split, 2–4 sentence groups, short-chunk batching
├── render/
│   ├── profiles.py               # load profile.toml + prompt files, versions
│   ├── prompts.py                # deterministic request building, cache breakpoints (R9)
│   ├── client.py                 # ModelClient protocol; AnthropicClient; streaming, fallbacks
│   ├── models.py                 # family → newest model resolution, previous-model fallback (R8a)
│   ├── preread.py                # pass 1, streamed, early hand-off of outline + glossary
│   ├── chunk_render.py           # pass 2, regenerate, sentence regenerate, repair
│   ├── alignment.py              # validator (R10)
│   ├── terms.py                  # term matching, source-offset resolution
│   ├── cache.py                  # request_hash, call log lookup (R11)
│   ├── cost.py                   # estimates, pricing.toml (R12)
│   └── jobs.py                   # in-process async render queue, resume
├── glossary/service.py           # precedence rules, merge of pre-read candidates
├── evaluation/
│   ├── runner.py                 # live eval: render, two judges, gates, report (R15)
│   ├── judges.py                 # rubric prompt, verdict merge, flagging
│   ├── seed.py                   # seeded-flaw generation + deterministic flaw checks (R15.3)
│   └── signals.py                # deterministic hedge/negation/term/alignment signals
├── server/
│   ├── app.py                    # FastAPI app, static mount, startup
│   ├── security.py               # Host/Origin/token middleware, headers, CSP (R13)
│   ├── routes_documents.py
│   ├── routes_reading.py         # unit view, stream (ndjson)
│   ├── routes_rendering.py
│   ├── routes_glossary.py
│   └── routes_settings.py
└── static/
    ├── index.html
    ├── css/ (reader.css, themes.css)
    ├── fonts/ (vendored WOFF2, OFL)
    └── js/ (main.js, api.js, library.js, import.js, boundaries.js, reader.js,
             alignment-hover.js, panel.js, keyboard.js, focus.js, settings.js)

profiles/
├── pricing.toml
└── philosophy/ (profile.toml, abbreviations.txt, hedge_cues.txt, prompts/*.md)

eval/
├── config.toml                   # judge families, gates, passage selection
├── passages/*.json               # ~120 public-domain passages with chapter context (no hand annotation)
├── seeded/                       # fixed seeded-flaw items with known answers (R15.3)
├── rubric.md                     # versioned judge rubric
└── results/                      # committed results per profile/prompt/model version

tests/
├── conftest.py                   # socket guard, temp data dir (with spaces/non-ASCII/long path)
├── fixtures/
│   ├── texts/                    # public-domain source texts (Gutenberg)
│   ├── make_pdfs.py              # generates fixture PDFs with PyMuPDF
│   └── recordings/               # scrubbed model responses keyed by request hash
├── unit/                         # segment, chunking, cleanup, pagelabels, boundaries, alignment,
│                                 # terms, cache, cost, glossary precedence, secrets redaction
├── integration/                  # import→boundaries→render (fake client)→view; API security; resume
└── ui/                           # Playwright: alignment, hover latency, keyboard, focus, toggles, contrast
```

**Structure Decision**: a single Python project (`src/` layout) that serves its own static UI. No
separate frontend project is needed because the UI has no build step. Profiles, eval data, and tests sit
at the repository root so prompt changes and their evaluation results travel together in one change.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|---|---|---|
| In-process background tasks (asyncio render queue, concurrency 4) inside the single app process | A 20-page chapter has ~40–150 chunks. The reader must be able to read completed rows while the rest stream (SC-010, US4 statuses), and the first chunk must warm the prompt cache before the rest fan out (R9) | Synchronous, request-scoped rendering would block the UI for minutes and lose progress when the tab closes. A separate worker process or job queue (Celery/RQ) adds a process and infrastructure, which Principle VIII forbids. Tasks share the event loop and the SQLite file, so there is still one process and one database |
| Playwright (dev-only dependency with a downloaded Chromium) | FR-021/SC-001 (row alignment), SC-002 (hover < 100 ms), FR-033/SC-006 (keyboard), and WCAG AA contrast can only be verified in a real browser layout engine | Unit tests of JS alone cannot measure layout or contrast, and manual checking is not repeatable. Playwright is dev-only and never shipped with the app |

## Risks and follow-ups

- **SC-010 (60 s to first row)** depends on pre-read latency. The mitigations are a streamed pre-read with
  outline and glossary emitted first, `low` effort for the pre-read, and the first chunk starting before the role
  notes finish. To be measured with `philreader eval --timing` during implementation. If the budget is missed,
  the profile can move the pre-read to a faster model, which is the owner's decision.
- **PyMuPDF AGPL** is fine for personal local use. Revisit it before any distribution (fallback: pypdfium2).
- **Automatic model upgrades** (R8a): the profile names a family (`opus`), and the app always uses that
  family's newest model. This avoids edits when a model is retired, but output quality can change without a prompt
  change. The app shows a notice and suggests running the evaluation set. If the new model rejects a request, the app
  falls back to the previous model. Set `pin` in the profile to freeze a model.
- **Refusal fallback** is enabled by default (`fallbacks = "default"`), so a declined request may be served by
  another model. The served model is recorded in provenance and shown in the call log. To turn this off, set
  `fallbacks = "none"` in the profile.
