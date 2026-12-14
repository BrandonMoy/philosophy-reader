# Source repair evaluation cases

Synthetic OCR damage (letter confusions, run-together words, stray symbols, fused footnote digits) applied to
**public-domain** philosophy text from `tests/fixtures/texts/`, with an answer key per case. Nothing here is
copyrighted. Regenerate with `uv run python eval/tools/build_source_repair.py` (deterministic seeds).

Each case: `original` (clean), `damaged`, `items` (damaged string, correct string, kind), `protected` strings
(bracketed words, a Greek word, a hyphenated coinage, Latin words) that must never change.

`uv run philreader eval --source-repair` repairs every case with the live model and scores two numbers
(constitution Principle X): the share of damaged words fixed (target ≥ 98%) and the share of correct words
changed (target < 0.5%). It costs money; the owner runs it.
