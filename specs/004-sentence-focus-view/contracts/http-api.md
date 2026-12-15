# HTTP API additions

Additions to [001](../../001-side-by-side-reader/contracts/http-api.md) and
[003](../../003-rendering-quality/contracts/http-api.md). Same Host, Origin, and token checks; same error shape.

## Changed: `GET /api/units/{unit_id}`

Served from storage, no model call. Additions:

```json
{
  "rows": [{"shown_version": {
    "role_in_paragraph": "… or null",
    "notes": [{"id": "…", "kind": "etymology", "sentence_id": "…", "start": 4, "end": 9, "text": "…",
               "disputed": true, "ref": {"unit_id": "…", "block_id": "…", "label": "§15"}}]
  }}],
  "context": [{"id": "…", "level": "section", "first_sentence_id": "…", "last_sentence_id": "…", "text": "…",
               "drawn_units": [{"id": "…", "title": "…"}], "earlier_text": false}],
  "rows_without_notes": 3
}
```

`start`/`end` are offsets in the row's `source.text`, like term offsets; null when the row is stale or the note
is a 003 ambiguity annotation. `ref` is null when the target is unknown. `role_in_paragraph` and `notes` are
fields of `shown_version` only, so they travel with every version the app sends (unit payload, events, and
version routes).

## Context levels

### `POST /api/units/{unit_id}/context/estimate`

Body: `{"level": "section"|"book", "first_sentence_id", "last_sentence_id", "regenerate": false}`

- Cached and not `regenerate`: `200 {"layer": {…}}`.
- Otherwise: `200 {"estimate_id", "est_usd_low", "est_usd_high", "auto": true|false}`; `auto` means at or under
  `context.auto_limit_usd`.
- `409 book_material_missing` `{"units_total", "units_read", "has_survey"}`: no call is possible (FR-015).
- `409 instructions_missing`: the prompt file is still a placeholder.

### `POST /api/units/{unit_id}/context`

Body: the same plus `estimate_id`. Returns `200 {"layer": {…}, "cost_usd"}` when the call finishes. Errors:
`409 estimate_required` / `estimate_expired`, `503 offline`, `502 model_failed` (nothing stored).

## Contents pre-read

- `POST /api/documents/{document_id}/contents-survey/estimate` → `{"estimate_id", "est_usd_low", "est_usd_high"}`
- `POST /api/documents/{document_id}/contents-survey` `{"estimate_id"}` → `200 {"book_map_version"}`

## Notes for older rows

A single row uses the existing `POST /api/chunks/{chunk_id}/regenerate`. A chapter:

- `POST /api/units/{unit_id}/add-notes/estimate` → the unit estimate shape; rows = ready, not reader-edited, not
  stale, `role_in_paragraph` NULL.
- `POST /api/units/{unit_id}/add-notes` `{"estimate_id"}` → `202 {"job_id"}`; events on the unit stream.

## Settings

`PATCH /api/settings` accepts the keys in [data-model.md](../data-model.md#settings-new-keys).
`context.prefetch: true` with a zero limit is `422`.
