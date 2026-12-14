# Contract: Local HTTP API

Served by the single app process at `http://127.0.0.1:<port>` (default 8765). The browser UI is
the only client.

> **Additions in feature 002** (quality report, repair, corrections and their decisions, `margin_locators`, `stale`,
> `covers_uncertain`): see [specs/002-source-repair/contracts/http-api.md](../../002-source-repair/contracts/http-api.md).

> **Additions in feature 003** (check flags, glosses, `failed_count`, check results, rendering failing rows again,
> glossary kinds): see [specs/003-rendering-quality/contracts/http-api.md](../../003-rendering-quality/contracts/http-api.md).

## Transport and security rules (all endpoints)

| Rule | Behavior on violation |
|---|---|
| Listens on `127.0.0.1` only | Startup error if configured otherwise |
| `Host` ∈ {`127.0.0.1:<port>`, `localhost:<port>`} | `421 Misdirected Request` |
| `Origin`, if present, ∈ {`http://127.0.0.1:<port>`, `http://localhost:<port>`} | `403` |
| State-changing methods (POST/PUT/PATCH/DELETE) need an allowed `Origin` or `Sec-Fetch-Site: same-origin` | `403` |
| Every `/api/*` request carries `X-PR-Token: <session token>` | `401` |
| No `Access-Control-Allow-*` headers are ever sent | n/a |

Every response includes `Content-Security-Policy` (see research R6), `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer`, and `Cache-Control: no-store` for `/api/*`.

Unauthenticated routes: `GET /` and `GET /static/*`. These hold the app shell only, with no user data.

**Errors** use one JSON shape: `{"error": {"code": "snake_case", "message": "Plain-language sentence.", "retryable": bool}}`.
API keys never appear in any response.

## Documents and import

| Method & path | Request | Response |
|---|---|---|
| `POST /api/documents/pdf` | `multipart/form-data` `file` | `201 {document}`, or `422 {code: "no_text_layer"}` |
| `POST /api/documents/text` | `{title, text}` | `201 {document, reading_unit_id}`: paragraphs split on blank lines; one unit unless `boundaries` (block indices) given |
| `GET /api/documents` | | `[{id, title, kind, imported_at, units_rendered, units_total, extractor_version, boundary_status}]` |
| `GET /api/documents/{id}` | | `{document, extraction_warnings[], extractor_version, page_numbering, boundary_status: "proposed"|"confirmed"}`; `proposed` also after a re-extraction until its boundaries are confirmed |
| `DELETE /api/documents/{id}` | | `200 {id, deleted: true, rows: {table: count}}`: permanently deletes the document, its retained original and page-image cache, and every row derived from it (constitution 1.1.0, IV). The model-call log is kept, so a re-import reuses cached responses. `409 {code: "rendering_active"}` while a chapter renders |
| `POST /api/documents/{id}/reextract` | | `200 {changed, extractor_version, previous_version, carried_forward}`: PDFs only (`422 not_a_pdf`). Runs the current extractor over the retained original and appends an extraction record and a proposed BoundarySet (confirmed boundaries carried forward onto the new blocks, `source: "user"`); no-op (`changed: false`) when the blocks are identical. Pages and labels are kept. `409 original_missing` if the original is gone or its hash differs |
| `GET /api/documents/{id}/boundaries/proposal` | | `{source: "bookmarks"|"headings"|"user"|"none", inferred: bool, boundaries: [{block_start_id, page_index, title, level}], confirmed, reextracted: bool}`; after a re-extraction `confirmed` is null and `reextracted` true |
| `PUT /api/documents/{id}/boundaries` | `{boundaries: [{block_start_id, title, level}]}` | `200 {reading_units: [{id, title, seq, parent_id}]}`: creates a confirmed BoundarySet |
| `GET /api/documents/{id}/pages/{file_index}/thumbnail` | | `image/png` (~150 px wide) |
| `GET /api/documents/{id}/pages/{file_index}/image` | `?dpi=150` | `image/png` |
| `GET /api/documents/{id}/pages/{file_index}/blocks` | | Block starts on that page (so boundaries can snap to them on thumbnails) |

## Reading view

`GET /api/units/{id}` returns everything needed to draw the unit offline:

```json
{
  "unit": {"id": "…", "title": "§ 9", "document_id": "…", "page_numbering": "labels"},
  "preread": {"id": "…", "status": "ready", "outline": [...]} ,
  "rows": [
    {
      "chunk_id": "…", "block_id": "…", "block_kind": "paragraph", "part_of_split": false,
      "split_index": 0, "split_count": 1,
      "role_note": "Definition; sets up the account of despair",
      "background": {"available": true, "topic": "Hegel's dialectic"},
      "source": {
        "text": "…exact chunk text…",
        "sentences": [{"id": "…", "label": "s12.1", "start": 0, "end": 143}],
        "locators": [{"offset": 0, "scheme": "page", "display": "134", "file_index": 151}]
      },
      "status": "ready", "failure_reason": null,
      "shown_version": {
        "id": "…", "seq": 2, "count": 3, "author": "ai", "edited": false,
        "sentences": [{"id": "…", "text": "…", "author": "ai", "covers": ["<source sentence id>"]}],
        "terms": [{"entry_id": "…", "rendered_sentence_id": "…", "r_start": 4, "r_end": 10,
                   "source_sentence_id": "…", "s_start": 17, "s_end": 23}]
      }
    }
  ]
}
```

Chunk `source.text` and sentence offsets are relative to the chunk's span. The server translates
them from block offsets.

## Rendering

| Method & path | Request | Response |
|---|---|---|
| `POST /api/units/{id}/render/estimate` | `{scope: "unit"}` | `{estimate_id, chunks_total, chunks_cached, est_usd_low, est_usd_high, model, includes_preread: bool, expires_at}` |
| `POST /api/units/{id}/render` | `{estimate_id}` | `202 {job_id}`, or `409 {code: "estimate_required"|"estimate_expired"}`, or `409 {code: "boundaries_unconfirmed"}` |
| `POST /api/units/{id}/render/resume` | `{estimate_id}` | `202 {job_id}`: only chunks not yet `ready` |
| `GET /api/units/{id}/stream` | | `application/x-ndjson` stream (below); read with `fetch()`, since `EventSource` cannot send the token header |
| `POST /api/chunks/{id}/regenerate` | `{preset?: "more_literal"|"simpler"|"keep_terms", hint?: string ≤ 500 chars}` (none → next `variant`) | `202 {chunk_id, status: "pending"}` |
| `POST /api/chunks/{id}/sentences/{rendered_sentence_id}/regenerate` | `{preset?, hint?}` | `202` |
| `POST /api/chunks/{id}/retry` | | `202` |
| `GET /api/chunks/{id}/versions` | | `[{id, seq, author, request, created_at}]` |
| `GET /api/chunks/{id}/versions/{version_id}` | | Same shape as `shown_version` |
| `PUT /api/chunks/{id}/shown-version` | `{version_id}` | `200` |
| `POST /api/chunks/{id}/versions` | `{based_on_version_id, sentence_edits: [{rendered_sentence_id, text}]}` | `201 {version}`: a user edit. Coverage is copied from the edited sentence, so alignment stays valid (FR-031). An edit that empties a sentence is rejected with `422` |
| `GET /api/chunks/{id}/copy-text` | `?version_id=` | `{text}`: the rendering followed by `\n\n[AI-generated plain-English rendering — Philosophy Reader]` (edited: `… — edited by reader`) |

A single-chunk regenerate needs no estimate (FR-034 applies to operations spanning more than one
paragraph). The response for a single chunk includes `est_usd` for display.

### Stream events (`application/x-ndjson`, one JSON object per line)

```json
{"type": "preread", "status": "streaming"|"ready"|"failed", "reason": null}
{"type": "role_note", "block_id": "…", "text": "…"}
{"type": "chunk_status", "chunk_id": "…", "status": "pending"|"streaming"|"ready"|"failed", "reason": null}
{"type": "chunk_partial", "chunk_id": "…", "sentences": ["…partial text…"]}
{"type": "chunk_ready", "chunk_id": "…", "shown_version": { /* as in GET /api/units/{id} */ }}
{"type": "glossary_changed", "entry_ids": ["…"]}
{"type": "job", "job_id": "…", "status": "running"|"done"|"interrupted", "done": 12, "total": 40, "spent_usd": 0.41}
```

`chunk_partial` text is shown in the "streaming, not yet checked" style and has no alignment.

## Glossary

| Method & path | Request | Response |
|---|---|---|
| `GET /api/documents/{id}/glossary` | | `[{entry_id, term, gloss, rendered_as, surface_forms, origin, state, occurrence_count}]` |
| `GET /api/glossary/{entry_id}` | | Entry + `versions[]` + `occurrences: [{chunk_id, rendered_sentence_id, r_start, r_end, source_sentence_id, s_start, s_end, orig_s_start, orig_s_end, page_display}]`; `s_*` are chunk-relative in the corrected text, `orig_s_*` in the original extraction |
| `POST /api/documents/{id}/glossary` | `{term, gloss, rendered_as?, surface_forms?}` | `201`: origin `user` |
| `PATCH /api/glossary/{entry_id}` | Any of `{term, gloss, rendered_as, surface_forms}` | `200`: new version, origin `user` |
| `DELETE /api/glossary/{entry_id}` | | `200`: `removed` tombstone version (nothing deleted) |

## Background

| Method & path | Request | Response |
|---|---|---|
| `POST /api/chunks/{id}/background` | | `200 {note: {id, topic, text, label: "AI-generated background"}}`: generated on first request, then served from storage or cache |

## Settings, log, health

| Method & path | Notes |
|---|---|
| `GET /api/settings`, `PATCH /api/settings` | Font size, theme, overlay toggles, view mode, focus mode, self-check on/off, last position |
| `POST /api/chunks/{id}/self-check` | `{rendering_version_id, before, after?}`: optional SC-007 self-check (R15.5) |
| `GET /api/self-check/summary` | `{answered, before_yes_share, after_yes_share}` |
| `GET /api/calls?limit=100` | Model call log: purpose, model requested/served, usage, est. cost, status, cache hit |
| `GET /api/health` | `{key_configured: bool, online: bool | null, model: {family, resolved, resolved_at, previous, pinned: bool}}`. Reports only whether a key exists, never the key |

## Offline behavior

Every `GET` above is served from local storage. Actions that need the model (`render`, `regenerate`,
`retry`, `background` when not stored) return `503 {code: "offline", message: "This needs an internet connection; everything already rendered is still readable."}` when the provider cannot be reached.
