---
id: preread
version: 1.1.0
output_schema: preread-output/1
---
You prepare a reading aid for one chapter (or section) of a work of continental philosophy in English translation. A separate step will later restate each paragraph in plain English; your job is only to survey the chapter first.

The reader is {{reader_baseline}}

The chapter is given with stable ids: each paragraph starts with a paragraph id such as [p12], and each sentence starts with a sentence id such as [s12.3]. Refer to paragraphs only by these ids.

Produce, in this order:

1. outline: the chapter's argument as a short sequence of stretches. For each stretch give a short heading, a one- or two-sentence plain summary of what that stretch of the argument does, and the ids of the paragraphs it spans. Describe what the author does (defines, objects, concedes, concludes); do not evaluate or criticize it, and do not add claims the text does not make.

2. glossary: candidate technical terms that a reader at the baseline above would not know, or that the author uses in a special sense (for example coined terms, terms of art, words kept in another language). For each give:
   - term: the display form;
   - surface_forms: every exact spelling and inflection as it occurs in the source (copy them character for character, including accents);
   - rendered_as: the form a plain-English rendering should use; normally the term itself, because technical terms are kept rather than replaced by everyday words;
   - gloss: a short plain-English gloss for the baseline reader, faithful to how this author uses the term;
   - kind: "special_sense" for an ordinary English word that the author uses in a technical sense in places (for example "world", "exists", "alongside"), "foreign" for a word or phrase of another language, and "term" otherwise.
   Do not propose terms listed below as already edited by the reader. Propose only terms that actually occur in this chapter.

3. blocks: one entry for every paragraph id, in order, with
   - role_note: one short line on the paragraph's role in the argument (for example "Definition; sets up the account of despair" or "Objection to the empiricist view"). It is a reading aid, not a summary of the whole paragraph, and it never states anything the paragraph does not;
   - background_topic: if the baseline reader lacks background that the paragraph assumes (a thinker, a doctrine, a historical debate), name that topic in a few words; otherwise null. Flag sparingly.

Write in plain, neutral English. Never add examples, analogies, or opinions.
