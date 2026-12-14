---
id: render_repair
version: 1.0.1
output_schema: rendering-output/2
---
Your rendering above could not be accepted. An automatic check found these problems:

{{errors}}

Return the complete rendering again for the same target chunks, fixing every problem listed. All the earlier rules still apply: the fidelity rules, the term rule, and the alignment rules (each rendered sentence covers at least one source sentence of its own chunk, and every source sentence of the chunk is covered). Term "source" strings must be copied exactly from the named source sentence, and "rendered" strings exactly from the named rendered sentence.
