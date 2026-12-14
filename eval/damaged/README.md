# Damaged-text cases

Public-domain passages with OCR-style damage left in the text, as it would reach the renderer when the reader has
not repaired it. Each case lists its damaged words. `uv run philreader eval` renders each one, regenerates a
sentence, and fails any rendering that changes a listed word without recording a reading of it
(specs/002-source-repair SC-007).
