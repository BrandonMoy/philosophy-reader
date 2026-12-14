# Quickstart: Validating Source Repair

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

How to prove the feature works end to end. Commands are `uv run …` entry points and work on Windows without a
POSIX shell (Principle XIII). Run them from the repository root.

## Prerequisites

- Feature 001 working: `uv sync`, tests pass offline (`uv run pytest`).
- An API key stored with `uv run philreader set-key` (only needed for the live repair evaluation and for a real repair).
- Fixtures: public-domain text and the generated damaged PDFs (`tests/fixtures/make_pdfs.py` builds them, including the
  damaged-OCR variants described in [research R10](research.md)).
- Optional: your own scan in `tests/fixtures/local/` (git-ignored) with a hand-corrected sample.

## 1. Offline checks (default test run, no network, no model)

```powershell
uv run pytest tests/unit/test_quality_score.py tests/unit/test_footnote_markers.py `
  tests/unit/test_repair_validator.py tests/unit/test_effective_text.py tests/unit/test_corrections_repo.py `
  tests/unit/test_pagelabels.py tests/integration/test_repair_api.py tests/ui/test_repair_view.py
```

Expected: all pass with the socket guard on. They check, in order:

| Area | Spec items |
|---|---|
| Page scoring labels clean and damaged fixture pages correctly | FR-001, SC-003 |
| Structural cleanup: fused footnote markers separated and linked; no page markers in the source cell text | FR-003–FR-006, SC-001, SC-002 |
| Repair validator: protected tokens, edit-size bound, 15% page limit, sentence boundary rule | FR-009–FR-012, FR-012a |
| Effective text and offset map; staleness derived from the text hash | FR-015–FR-017 |
| Decisions are append-only and survive a second repair pass | FR-018 |
| Printed page numbers and marginal pagination; labeled fallback | FR-019, FR-020, SC-006 |
| UI: marks, hover original, `o` toggle, banner dismissible, per-row controls on hover or focus | FR-013, FR-016b |

## 2. Try it by hand

```powershell
uv run philreader serve
```

1. Import a damaged fixture PDF (`tests/fixtures/generated/damaged_ocr.pdf`). The library shows
   **Text quality: damaged** and the banner lists the worst pages.
2. Open the unit. No `PDF p. N` text appears inside any sentence; page breaks show in the margin only.
3. Press **Repair damaged pages**, read the estimate, confirm once. Rows update as groups finish.
4. Corrected words carry a thin underline. Hover or focus one: the popover shows the original. Press `o` to see
   the original extraction, and `o` again to return. Press `5` to hide marks.
5. Reject one correction. Its sentence reverts and only the renderings covering it show the **stale** chip.
6. Open a page's review panel, **Accept all on this page**: no rendering becomes stale (no text changed).
7. Run **Repair** again on the same pages: your rejected correction does not come back.
8. Render a chunk that still has an uncertain span: it renders and shows **covers uncertain source** on hover.

## 3. Live evaluation (separate command, costs money; Principle XI)

```powershell
uv run philreader eval --source-repair
```

Repairs the synthetic damaged passages and scores them against the answer key. Expected, per
[SC-004](spec.md): at least 98% of word-level OCR errors fixed and under 0.5% of correct words (including
bracketed foreign words, Greek, and coinages) changed. Results go to `eval/results/` and are committed with any
change to `profiles/philosophy/prompts/repair.md`, `render.md`, or `profile.toml` (Principle X).

## 4. Local copyrighted sample (optional, never committed)

With a scan and its hand-corrected sample in `tests/fixtures/local/`:

```powershell
uv run pytest tests/local -m local
```

Skipped when the folder is missing. It repeats the SC-001 to SC-006 checks on your real scan.

## Success criteria map

| Criterion | Where it is checked |
|---|---|
| SC-001 zero page markers in body text | `tests/ui/test_repair_view.py`, `tests/unit/test_extract_structure.py` |
| SC-002 ≥ 95% footnote markers separated and linked | `tests/unit/test_footnote_markers.py` |
| SC-003 ≥ 95% pages classified correctly | `tests/unit/test_quality_score.py` |
| SC-004 ≥ 98% fixed, < 0.5% wrongly changed | `philreader eval --source-repair` |
| SC-005 100% of corrections viewable beside original | `tests/integration/test_repair_api.py`, UI test |
| SC-006 ≥ 95% paragraphs with printed page | `tests/unit/test_pagelabels.py`, quality report |
| SC-007 every source-vs-render difference is a recorded correction | `tests/integration/test_render_from_effective.py` |
| SC-008, SC-009 review in place; no mandatory review | `tests/ui/test_repair_view.py` |
