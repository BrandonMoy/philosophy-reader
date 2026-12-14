# Contract: HTTP API additions (source repair)

Additions to the [001 local HTTP API](../../001-side-by-side-reader/contracts/http-api.md). Every
transport and security rule there applies unchanged (loopback, Host/Origin checks, `X-PR-Token`, no CORS,
errors in the `{"error": {...}}` shape). Nothing here sends page images or data other than the confirmed
repair requests to the model provider.

## Quality

| Method & path | Request | Response |
|---|---|---|
| `GET /api/documents/{id}/quality` | | `{verdict: "clean"\|"damaged"\|"unusable", scorer_version, pages: [{file_index, label, score, verdict, reasons: [{signal, count}]}], worst_pages: [file_index…], structure: {footnote_markers_found, linked, unlinked, printed_page_paragraphs, total_paragraphs}, repair: {available: bool, held_pages: [file_index…], corrections: {applied, accepted, rejected, edited, uncertain}}}`. Scores a document on first call if it has no report (no model call, no cost) |
| `GET /api/documents` | | Existing list, plus `quality: "clean"\|"damaged"\|"unusable"\|null` per document |

## Repair

| Method & path | Request | Response |
|---|---|---|
| `POST /api/documents/{id}/repair/estimate` | `{pages?: [file_index…]}` (omitted: all damaged pages) | `{estimate_id, groups_total, groups_cached, pages: […], est_usd_low, est_usd_high, model, expires_at}`; `409 {code: "not_damaged"}` for a clean document; `409 {code: "unusable"}` for an unusable one |
| `POST /api/documents/{id}/repair` | `{estimate_id}` | `202 {job_id}`, or `409 {code: "estimate_required"\|"estimate_expired"}`. One estimate and one confirmation cover all chosen pages (clarified) |
| `GET /api/documents/{id}/repair/stream` | | `application/x-ndjson`: `{"type": "repair_group", "group": 3, "status": "running"\|"done"\|"failed", "reason": null, "flagged_pages": [file_index…]}`, `{"type": "repair_job", "status": "running"\|"done"\|"partial", "done": 3, "total": 9, "spent_usd": 0.18}`, `{"type": "unit_changed", "unit_id": "…"}` (so an open reading view reloads) |

A repair job reuses the in-process job queue from 001 (no new process). Confident corrections take effect
when their group finishes. Renderings of changed text become stale by the derived rule in the data model.

## Corrections

| Method & path | Request | Response |
|---|---|---|
| `GET /api/documents/{id}/corrections` | `?page=<file_index>&status=<applied\|accepted\|rejected\|edited\|uncertain\|held>` | `[{id, block_id, sentence_id, orig_start, orig_end, original, replacement, suggestion, kind, confidence, status, note, page: {file_index, display}, ai_generated: true}]` |
| `POST /api/corrections/{id}/decision` | `{decision: "accept"\|"reject"\|"edit"\|"leave", replacement?: string ≤ 500 chars}` (`author` is set by the server: `reader` for typed text and for reject/leave, `ai_suggestion` for an accepted model suggestion; `replacement` required for `edit`, optional for `accept` on an uncertain span with a suggestion) | `200 {correction, stale_chunks: [chunk_id…]}`. Stored as a new decision; nothing is overwritten |
| `POST /api/documents/{id}/pages/{file_index}/corrections/accept-all` | | `200 {accepted: n, stale_chunks: []}`: accepts all *applied* corrections on that page; uncertain spans and held-for-review proposals are untouched |
| `POST /api/documents/{id}/pages/{file_index}/corrections/release-held` | | `200 {applied: n, stale_chunks: […]}`: the reader chooses "apply anyway" for a page held for manual review. Each held proposal gets an `accept` decision (author `reader`), takes effect, and stays individually reversible; no model call. Leaving the page as extracted needs no request. |

A decision on a span with no correction row (re-deciding an old span) is not possible: decisions always refer
to an existing correction's span.

## Reading view (changes to `GET /api/units/{id}`)

Each row's `source` gains:

```json
{
  "text": "…effective chunk text (original text with corrections in force)…",
  "original_text": "…exact original chunk text, always present…",
  "sentences": [{"id": "…", "label": "s12.1", "start": 0, "end": 143}],
  "marks": [
    {"id": "…", "kind": "corrected", "status": "applied", "start": 18, "end": 22,
     "original": "wiH", "confidence": "confident", "ai_generated": true},
    {"id": "…", "kind": "uncertain", "start": 60, "end": 74, "original": "~~s?tution",
     "suggestion": null, "note": "damaged beyond a confident fix"}
  ],
  "footnote_refs": [{"offset": 31, "marker": "2", "note_block_id": "…", "linked": true}],
  "locators": [{"offset": 0, "scheme": "page", "display": "134"}],
  "margin_locators": [{"offset": 0, "display": "H. 54"}]
}
```

- `text` and every offset in `sentences`, `marks`, `footnote_refs`, and `locators` are relative to the
  **effective chunk text**. `original_text` has no corrections, so the client can show the original
  extraction by swapping texts (the `o` toggle) without another request; marks carry `original` for hover.
- A mark's `start`/`end` cover the *replacement* in `text` (or the uncertain span).
- Rendering fields gain `stale: bool` and `covers_uncertain: bool` (derived, see the data model). The `unit` object gains `stale_count` (number of stale renderings in the unit) so the header can show it without per-row hover (spec FR-017a).
  `term_occurrences` offsets are omitted when `stale` is true.
- Pasted-text documents have `marks: []`, `footnote_refs: []`.

## Settings

`PATCH /api/settings` accepts `repair.max_page_change` (0.05–0.40), `view.show_corrections` (bool), and
`view.show_original` (bool).
