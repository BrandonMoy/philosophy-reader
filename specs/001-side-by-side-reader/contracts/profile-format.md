# Contract: Rendering Profile and Prompt Files

Profiles hold everything genre-specific (Principle IX) and are versioned in the repository
(Principle X). The core code never branches on genre. It loads a profile by id and reads only its data.

## Layout

```text
profiles/
├── pricing.toml                      # $/MTok per model: input, output, cache_read, cache_write_5m, cache_write_1h
└── philosophy/
    ├── profile.toml
    ├── abbreviations.txt             # sentence-segmenter non-breaking abbreviations (one per line)
    ├── hedge_cues.txt                # cues used by deterministic eval checks
    └── prompts/
        ├── preread.md
        ├── render.md
        ├── render_sentence.md
        ├── render_repair.md      # output repair: retry after malformed model output (not source correction)
        └── background.md
```

## `profile.toml`

```toml
id = "philosophy"
version = "1.0.0"                 # bump on ANY change to this file or its prompts
name = "Continental philosophy (English translation)"

[reader_baseline]
description = "An educated generalist who has heard of Descartes and existentialism but knows no Kant, Hegel, or phenomenology."

[model]
family = "opus"                   # resolved at startup to the newest model in this family (research R8a)
pin = ""                          # optional exact model id; when set, it overrides `family`
fallbacks = "default"             # server-side refusal fallback (research R8)
preread_effort = "low"
render_effort = "medium"
background_effort = "medium"
max_tokens_preread = 32000
max_tokens_render = 16000

[chunking]
split_over_words = 250
group_min_sentences = 2
group_max_sentences = 4
group_target_words = [90, 180]
batch_short_under_words = 40
batch_max_chunks = 5

[context]
preceding_blocks = 2

[[presets]]
id = "more_literal"
label = "More literal"
instruction = "Stay closer to the source's sentence structure and wording; prefer the author's own phrasing where it is already plain."

[[presets]]
id = "simpler"
label = "Simpler"
instruction = "Use shorter sentences and more everyday syntax, without dropping any claim, hedge, or term."

[[presets]]
id = "keep_terms"
label = "Keep more original terms"
instruction = "Keep more of the author's distinctive vocabulary in place, glossing it briefly rather than paraphrasing it."
```

## Prompt files

Each prompt is Markdown with front matter:

```markdown
---
id: render
version: 1.0.0
output_schema: rendering-output/1
---
<instructions; may use {{reader_baseline}}, {{preset_instruction}}, {{hint}} placeholders>
```

Rules:

- `render.md` MUST state the fidelity rules of FR-009 / Principle I (no added, omitted, strengthened,
  or weakened claims; keep hedges, negations, conditionals, qualifications; no examples, analogies,
  evaluation, or critique), the term rule of FR-011, and the alignment rules of FR-014.
- A user hint is inserted in a clearly delimited block and treated as a style request. It can never
  override the fidelity rules.
- Placeholders are filled deterministically. The filled system prompt for a given profile version
  is byte-identical across requests, which keeps the prompt cache valid (research R9).
- `(profile.version, prompt.version)` is recorded on every ModelCall.

## Change procedure (Principle X)

1. Edit the prompt or profile and bump its `version`.
2. `uv run philreader eval --profile philosophy` (live; asks for cost confirmation).
3. Commit the new `eval/results/<date>-philosophy-<version>.{json,md}` in the same change. A
   change is acceptable only if the run passes the judge gates and stays at ≥ 95% clean (research R15.4).
4. Changes to `eval/rubric.md` or the judge families follow the same procedure. Because they change the
   measuring instrument, the run must also pass the judge gates on the unchanged seeded set.
