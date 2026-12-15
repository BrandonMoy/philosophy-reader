# Quickstart: validating the focus view

## Before you start

- The owner has updated `render_philosophy.md` and written `context_section.md`, `context_book.md`, and
  `preread_contents.md` ([plan](plan.md#prompt-files-owners-work)). Without them, sections 3–4 show "instructions
  not written".
- An API key, and a §12 import for the live checks. The offline tests need neither.

```powershell
uv sync
uv run pytest                 # offline; includes the Playwright UI tests
uv run philreader serve
```

## 1. Focus view (US1, US4)

Open a rendered chapter. Expect the focus view with the first sentence lit. Walk §12 with `j`/`k` at 1366×768:
nothing covers the text. Press `w` twice: same sentence. Press `d`, `Esc`, then `j`. With the pointer off the
page, no action buttons are visible; `Tab` to a paragraph shows them.

## 2. Notes (US2, SC-003)

Regenerate §12 (or "Add notes"). Expect term-sense notes on "exists", "in", "world"; a note on the chair touching
the wall; scare-quote notes on 'in' and 'obvious'; a disputed etymology note on innan/colo/bin/bei. Hover each:
the right words highlight. A cross-reference link jumps and `Backspace` returns. An older rendering offers
regeneration and keeps its earlier version.

## 3. Context levels (US3, SC-002, SC-006)

Press `z` three times. Paragraph shows at once; section asks with a price and arrives within 8 s. Move away and
back: instant, and the call log (`GET /api/calls`) gains nothing. Stop the network: cached levels still read; an
uncached one says the network is needed.

## 4. Book level (US5, SC-008)

In a document with one unit pre-read, open *In the book*: it names what is missing and offers the contents
pre-read; the call log gains nothing. Accept, confirm the price, open it again: an explanation listing its units.

## 5. Cost controls

Set a per-call limit of $0.02: opening a section level loads it after a short pause without asking. Turn on
prefetch: a confirmation appears; moving then logs calls for at most the next two sentences.

## 6. Evaluation (Principle X, live cost)

```powershell
uv run philreader eval seed
uv run philreader eval
uv run philreader eval --rendering
```

Record the results with the prompt change. The §12 case in `tests/fixtures/local/eval/` gains `expected_notes`
for SC-003.
