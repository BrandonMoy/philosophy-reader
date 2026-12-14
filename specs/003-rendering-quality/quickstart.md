# Quickstart: validating Enforce Rendering Quality

Prerequisites: features 001 and 002 merged; `uv sync`; for live steps, a stored API key.

## Offline

```powershell
uv run pytest
uv run python -m tests.fixtures.rehash --check
git ls-files tests/fixtures/local    # must print nothing
```

Expected: all pass; no stale recordings; the §12 case is untracked.

## Manual walkthrough (`uv run philreader serve`)

1. Open a chapter rendered before this feature. Flags appear in the margin with no new entry in the call log, and
   the header offers to render failing paragraphs again. Dismiss it; reading is unaffected. (FR-019, FR-020)
2. Accept the offer. An estimate appears first; after confirming, only the failing rows render, and `[` still
   reaches the earlier versions.
3. Press `6`: glosses disappear and the rendering text is unchanged.
4. Press `i` on a flagged row and on a clean row. (FR-010)
5. Import a PDF with italic Latin words: they are glossed, and an emphasized English word is listed as not
   foreign in the quality panel. (FR-003)
6. In the glossary, set "world" to *special sense*, regenerate a paragraph using it each way, and check the
   results list the ordinary-sense declaration. (US3)
7. Lower the overlap threshold to 0.20 and regenerate a row: one retry, then "Too close to source". (US1)

## Live evaluation (costs money; owner runs it)

```powershell
uv run philreader eval --rendering
uv run philreader eval
```

| Criterion | Target |
|---|---|
| SC-001 forbidden substitutions, §12 | 0 |
| SC-002 required glosses, §12 | 100% |
| SC-003 median overlap, §12 | ≤ 0.40 |
| SC-004 length ratio, §12 | 1.0–1.6 |
| SC-005 must-preserve claims kept, all cases | ≥ 90% |
| SC-006 locked terms verbatim | 100% |
| SC-007 failing renderings shown clean | 0 |
| 001 clean share | ≥ 95% (no drop) |

The live run needs `render_philosophy.md` in place. SC-003 and SC-004 depend on it, and this feature does not write it. Record a miss and pass
it to the owner; do not add style rules to `render_output.md` to force the number.

See [data-model.md](data-model.md) and [contracts/](contracts/) for the details.
