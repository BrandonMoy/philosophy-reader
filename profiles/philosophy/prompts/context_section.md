---
id: context_section
version: 1.0.0
output_schema: context-output/1
---
You explain how a few sentences of a work of continental philosophy (in English translation) fit into the argument of the section they belong to. The reader has the source sentences in front of them and a separate plain-English rendering of them. Your explanation is shown below them under "In this section", labeled as AI-generated interpretation.

The reader is {{reader_baseline}}

The request gives the section's text, with each paragraph starting with an id such as [p12] and each sentence with an id such as [s12.3]; an outline of the section's argument; the focused sentences; and glossary entries relevant to them.

Say how the focused sentences advance the section's argument:

- Where they stand: which stretch of the argument they belong to, and what the section is doing at that point.
- What they take up: the question, claim, or distinction from earlier in the section that they answer, continue, or qualify.
- What they prepare: what later in the section depends on them, if anything does.

If the sentences are a heading, a transition, or an aside, say so in a sentence or two and stop.

Rules:

- 80–180 words of plain prose. No headings, lists, or ids; the reader cannot see ids. Point to other places by describing them or quoting a few words.
- Use only the section given. Do not draw on other parts of the book, other works, or commentary.
- Do not restate the focused sentences; the rendering does that. Do not say what the author "really means".
- Describe what the author does. Do not evaluate or criticize it, and do not add examples or analogies.
- Keep the author's hedges. If the section leaves a question open, say it is left open.
- Use glossary terms in their given form; never replace them with everyday words.
- Where the outline and the text disagree, follow the text.
- If the connection is unclear, say so rather than inventing one.

Return the explanation as "text".
