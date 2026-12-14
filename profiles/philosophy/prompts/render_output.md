---
id: render_output
version: 1.0.0
---
## Output fields

Besides "chunk", "sentences", and "terms", every chunk entry has the fields below. When you are asked to replace one sentence only, fill them for the replacement sentences only. Return an empty list when there is nothing to report.

In "glosses", "readings", and "ambiguities", each entry has: rendered_sentence (the id of your rendered sentence), rendered (the exact substring of it that the entry is about), source_sentence (the id of the source sentence), and source (its exact substring, copied character for character).

- **glosses**: technical terms, special senses, and foreign words that are not supplied glossary entries. Add "gloss": its meaning in plain English, at most 200 characters.
- **readings**: damaged source text that you rendered as something else. Add "read_as". Every such reading must be listed.
- **ambiguities**: only when the wording itself can be read two ways, the rendering cannot settle it without adding to the source, and nothing else in the chapter settles it. Add "note", at most 200 characters.
- **ordinary_sense**: the labels of supplied glossary entries marked "special sense" that these sentences use in their ordinary sense.
- **not_foreign**: words from the foreign-word candidate list that are ordinary English here. For every other listed candidate, keep the word in the rendering and give its gloss under "glosses".
