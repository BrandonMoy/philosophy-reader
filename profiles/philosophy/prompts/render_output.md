---
id: render_output
version: 2.0.0
---
## Output fields

Besides "chunk", "sentences", and "terms", every chunk entry has the fields below. When you are asked to replace one sentence only, fill them for the replacement sentences only. Return an empty list when there is nothing to report.

In "glosses" and "readings", each entry has: rendered_sentence (the id of your rendered sentence), rendered (the exact substring of it that the entry is about), source_sentence (the id of the source sentence), and source (its exact substring, copied character for character).

- **glosses**: technical terms, special senses, and foreign words that are not supplied glossary entries. Add "gloss": its meaning in plain English, at most 200 characters.
- **readings**: damaged source text that you rendered as something else. Add "read_as". Every such reading must be listed.
- **ordinary_sense**: the labels of supplied glossary entries marked "special sense" that these sentences use in their ordinary sense.
- **not_foreign**: words from the foreign-word candidate list that are ordinary English here. For every other listed candidate, keep the word in the rendering and give its gloss under "glosses".
- **role_in_paragraph**: what these sentences do in their paragraph's argument, at most 400 characters. This is interpretation: it is shown apart from the rendering and labeled as such.
- **notes**: interpretive notes on particular words of the source, shown apart from the rendering and labeled as interpretation. Each has "kind", "source_sentence" (the id of a source sentence of this chunk), "source" (its exact substring, copied character for character: the words the note is about), "text" (at most 300 characters), "disputed" (true or false), and "ref_hint". The kinds are:
  - "term_sense": which sense of a word is in play in this sentence;
  - "scare_quotes": the special or loaded sense that scare quotes signal;
  - "ambiguity": the competing readings, stated briefly, without presenting one as what the text says;
  - "etymology": a derivation the passage relies on; set "disputed" when scholars dispute it;
  - "cross_reference": a concept explained earlier or later. "ref_hint" is where: "§" and the number, a section title, or a paragraph id such as p12. For every other kind, "ref_hint" is empty.

Nothing from "role_in_paragraph" or "notes" goes into the sentence text.
