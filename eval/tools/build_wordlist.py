"""Build src/philreader/ingest/wordlist.txt from the public-domain texts already in the repository.

Run: ``uv run python eval/tools/build_wordlist.py``

The list is the set of lowercase alphabetic words found in ``eval/passages/*.json`` and
``tests/fixtures/texts/*.txt`` (all Project Gutenberg texts; see the SOURCES.md files). It is a
scoring aid for the text-quality check (specs/002-source-repair research R1), not a dictionary.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "src" / "philreader" / "ingest" / "wordlist.txt"
WORD = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def main() -> None:
    counts: dict[str, int] = {}
    texts = []
    for p in sorted((ROOT / "eval" / "passages").glob("*.json")):
        texts.extend(_strings(json.loads(p.read_text(encoding="utf-8"))))
    for p in sorted((ROOT / "tests" / "fixtures" / "texts").glob("*.txt")):
        texts.append(p.read_text(encoding="utf-8"))
    for t in texts:
        for w in WORD.findall(t):
            w = w.lower().split("'")[0]
            if len(w) >= 1:
                counts[w] = counts.get(w, 0) + 1
    words = sorted(w for w, n in counts.items() if n >= 2 or len(w) <= 3)
    OUT.write_text("\n".join(words) + "\n", encoding="utf-8")
    print(f"{len(words)} words written to {OUT}")


if __name__ == "__main__":
    main()
