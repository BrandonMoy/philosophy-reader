# wordlist.txt provenance (Principle VI)

`wordlist.txt` holds the lowercase alphabetic words found in the public-domain Project Gutenberg texts
already in this repository (`eval/passages/*.json`, `tests/fixtures/texts/*.txt`; sources in the two
`SOURCES.md` files). Words that occur at least twice, plus all words of three letters or fewer, are kept.
It is built by `eval/tools/build_wordlist.py` and is a scoring aid for the text-quality check, not a
dictionary: an unknown word only raises a page's score slightly, and recurring tokens are never counted.
No network access is used at runtime.
