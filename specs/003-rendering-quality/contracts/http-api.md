# HTTP API additions

Additions to the [001 API](../../001-side-by-side-reader/contracts/http-api.md) and
[002's](../../002-source-repair/contracts/http-api.md). Same Host/Origin/token rules.

## Unit payload (`GET /api/units/{id}`, `chunk_ready` event)

`unit` gains `failed_count`: rows whose shown version is flagged and can be rendered again (research R6).

`shown_version` gains:

```json
{
  "quality": { "flags": ["too_close"], "checked": true },
  "readings": [{ "rendered_sentence_id": "…", "r_start": 0, "r_end": 4, "source": "wiH", "read_as": "will" }],
  "ambiguities": [{ "rendered_sentence_id": "…", "r_start": 9, "r_end": 20, "note": "this can mean … or …" }],
  "glosses": [
    { "rendered_sentence_id": "…", "r_start": 4, "r_end": 13, "text": "…",
      "source": "glossary_ai | glossary_user | model" }
  ]
}
```

- A stale version that was never checked has `quality: { "flags": [], "checked": false }`. Every other shown
  version has `checked: true`.
- `glosses` holds the first occurrence per paragraph only.
- Opening a unit checks unchecked, non-stale shown versions first (no model call).

## Quality record

`GET /api/versions/{version_id}/quality` → `200` with every field of RenderingQuality's `quality`, entry ids resolved to terms,
and `attempts: [{version_id, seq, flags}]`. `404` if the version has no result.

## Render failing rows again

| Method & path | Request | Response |
|---|---|---|
| `POST /api/units/{id}/rerender-failed/estimate` | | `200 {estimate_id, rows, rows_cached, est_usd_low, est_usd_high, model, expires_at}` |
| `POST /api/units/{id}/rerender-failed` | `{estimate_id}` | `202 {job_id}`; `409 estimate_required` / `estimate_expired` / `busy`; `503 offline` |

Events use the existing unit stream. The estimate fixes the set of rows.

## Glossary

A `flags` value is one of `too_close`, `missing_gloss`, `term_changed`, `unmarked_reading`, `unverified`.

Entry create and edit accept `kind` and `confusable_with` (list of strings, each ≤ 80 characters); entries return
them.

## Settings

`PATCH /api/settings` accepts `checks_overlap_threshold` (0.20–0.95), `overlays.glosses`, and `overlays.flags`.

## Existing endpoints

Render, regenerate, and retry estimates now include the retry allowance. Their shapes are unchanged.
