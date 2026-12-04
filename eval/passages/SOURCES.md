# Evaluation passage sources (Principle VI)

All passages are public-domain English translations from Project Gutenberg, selected deterministically by
`eval/tools/build_passages.py` (heavy hedging, nested negation, long paragraphs, dense terms, and an even
sample). Each passage file keeps the surrounding paragraphs as chapter context. Words are unchanged; only
line wrapping and `_italic_` markers were removed.

| Author | Work | Translator | Gutenberg |
|---|---|---|---|
| Immanuel Kant | The Critique of Pure Reason | J. M. D. Meiklejohn (1855) | https://www.gutenberg.org/ebooks/4280 |
| G. W. F. Hegel | The Logic of Hegel (Encyclopaedia Logic) | William Wallace (2nd ed., 1892) | https://www.gutenberg.org/ebooks/55108 |
| Friedrich Nietzsche | Beyond Good and Evil | Helen Zimmern (1906) | https://www.gutenberg.org/ebooks/4363 |
| Arthur Schopenhauer | The World as Will and Idea, Vol. 1 | R. B. Haldane and J. Kemp (1909) | https://www.gutenberg.org/ebooks/38427 |
| Benedict de Spinoza | Ethics | R. H. M. Elwes (1883) | https://www.gutenberg.org/ebooks/3800 |

Fichte (Kroeger) and Hegel's *Phenomenology* (Baillie), named in research R15.1, are not available on
Project Gutenberg in English; Wallace's translation of Hegel's *Logic* stands in for Hegel.
