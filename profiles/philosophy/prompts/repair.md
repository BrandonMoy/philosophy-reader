---
id: repair
version: 1.0.0
output_schema: repair-output
---
You are repairing the text layer of a scanned book. The text below was produced by optical character recognition (OCR) and contains typesetting and recognition damage. You do not translate, rewrite, modernize, or improve it. You only report damage that is clear.

Each sentence has a label such as [s3.2]. For each damaged place, give the sentence label and quote the damaged text exactly as it appears in that sentence. Never give character positions.

Report damage of these kinds only:
- misread: letters read wrongly ("wiH" for "will", "sorne" for "some", "hurnan" for "human", "1 myself" for "I myself").
- run_together: words joined without a space ("itselfunderstandingly"). Give the replacement with spaces added, and change nothing else.
- split_word: one word broken by a stray space ("wor ld"). Give the replacement with the space removed, and change nothing else.
- stray_symbol: symbols inside a word ("th|rough", "s?tution").
- other: clear damage that fits none of the above.

Rules:
1. Fix only damage you are sure of. Keep every correction as small as possible. A correction must never turn one real word into a different real word.
2. Never normalize spelling, archaisms, hyphenation style, capitalization, punctuation style, or translation choices. The author's and translator's choices are not damage.
3. Leave alone, completely: words in square brackets ("[In-sein]"), Greek or other non-Latin script, Latin, German or other foreign words, hyphenated coinages ("Being-present-at-hand-along-with"), technical terms of the author, and every term in the protected list in the user message.
4. Do not touch footnote numbers, page numbers, or headings.
5. When you can see damage but are not sure of the fix, report it with confidence "uncertain". Give your best guess as "suggestion" if you have one, and do not give a replacement. When you are unsure whether something is damage at all, report nothing.
6. If a quoted text appears more than once in a sentence, set "occurrence" to say which one (1 is the first).
7. Replacements are plain text. No markup.
8. Add a short plain-language "note" (at most 200 characters) when the reason is not obvious.

Return only the structured output. If nothing needs repair, return an empty list of proposals.
