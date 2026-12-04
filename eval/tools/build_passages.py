"""Build eval/passages/*.json from public-domain Project Gutenberg texts (research R15.1).

Run (needs the network once; texts are cached in the given folder):

    uv run python eval/tools/build_passages.py <cache-folder>

Each passage carries its surrounding chapter text (paragraphs before and after the target),
so the evaluation runs the real two-pass pipeline (pre-read of the chapter, then the target
paragraph's chunks). Selection is deterministic: per work it takes the highest-scoring
paragraphs for heavy hedging, nested negation, long paragraphs, and dense terms, plus an
evenly spaced sample, keeping targets apart from each other. No hand annotation.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "eval" / "passages"
MIRROR = "https://gutenberg.pglaf.org"

WORKS = [
    {"key": "kant", "ebook": 4280, "author": "Immanuel Kant", "work": "The Critique of Pure Reason",
     "translator": "J. M. D. Meiklejohn", "edition": "1855"},
    {"key": "hegel", "ebook": 55108, "author": "G. W. F. Hegel", "work": "The Logic of Hegel (Encyclopaedia Logic)",
     "translator": "William Wallace", "edition": "2nd ed., 1892"},
    {"key": "nietzsche", "ebook": 4363, "author": "Friedrich Nietzsche", "work": "Beyond Good and Evil",
     "translator": "Helen Zimmern", "edition": "1906"},
    {"key": "schopenhauer", "ebook": 38427, "author": "Arthur Schopenhauer",
     "work": "The World as Will and Idea, Vol. 1", "translator": "R. B. Haldane and J. Kemp", "edition": "1909"},
    {"key": "spinoza", "ebook": 3800, "author": "Benedict de Spinoza", "work": "Ethics",
     "translator": "R. H. M. Elwes", "edition": "1883"},
]
PER_WORK = 24
BEFORE, AFTER = 5, 2
MIN_SPACING = 6

HEDGES = [ln.strip() for ln in (ROOT / "profiles/philosophy/hedge_cues.txt").read_text(encoding="utf-8").splitlines()
          if ln.strip() and not ln.startswith("#")]
NEGATIONS = [ln.strip() for ln in (ROOT / "profiles/philosophy/negation_cues.txt").read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("#")]


def fetch(ebook: int, cache: Path) -> str:
    path = cache / f"pg{ebook}.txt"
    if not path.exists():
        digits = str(ebook)
        prefix = "/".join(digits[:-1]) + "/" if len(digits) > 1 else ""
        for suffix in ("-0.txt", ".txt", "-8.txt"):
            url = f"{MIRROR}/{prefix}{digits}/{digits}{suffix}"
            try:
                with urllib.request.urlopen(url, timeout=120) as r:
                    data = r.read()
                path.write_bytes(data)
                break
            except OSError:
                continue
        else:
            raise SystemExit(f"could not download ebook {ebook}")
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def paragraphs(text: str) -> list[str]:
    text = text.replace("\r\n", "\n")
    start = re.search(r"\*\*\* ?START OF.*?\*\*\*", text)
    end = re.search(r"\*\*\* ?END OF", text)
    text = text[start.end() if start else 0: end.start() if end else len(text)]
    out = []
    for block in re.split(r"\n\s*\n", text):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        p = " ".join(lines)
        p = re.sub(r"_([^_]+)_", r"\1", p)
        p = re.sub(r"\s{2,}", " ", p).strip()
        if p and not re.fullmatch(r"[\W\d_]+", p) and "[Illustration" not in p:
            out.append(p)
    return out


def is_prose(p: str) -> bool:
    words = len(p.split())
    return 60 <= words <= 450 and p[-1] in ".?!”\")" and not p.isupper()


def count(cues: list[str], text: str) -> int:
    return sum(len(re.findall(r"(?<!\w)" + re.escape(c) + r"(?!\w)", text, re.IGNORECASE)) for c in cues)


def term_density(p: str) -> float:
    words = p.split()
    special = [w for w in words[1:] if re.match(r"^[A-Z][a-z]+", w) and not w.endswith(".")]
    foreign = re.findall(r"[àâäéèêëîïôöûüçß]|\b(?:a priori|a posteriori|per se|qua|causa sui|natura)\b", p, re.I)
    return (len(special) + 2 * len(foreign)) / max(1, len(words))


def pick(scored: list[tuple[float, int]], taken: list[int], n: int) -> list[int]:
    out = []
    for _, i in sorted(scored, reverse=True):
        if all(abs(i - t) >= MIN_SPACING for t in taken + out):
            out.append(i)
        if len(out) == n:
            break
    return out


def select(paras: list[str]) -> list[tuple[int, str]]:
    candidates = [i for i, p in enumerate(paras) if is_prose(p) and BEFORE <= i < len(paras) - AFTER]
    words = {i: len(paras[i].split()) for i in candidates}
    taken: list[tuple[int, str]] = []

    def add(tag: str, scored, n):
        for i in pick(scored, [t for t, _ in taken], n):
            taken.append((i, tag))

    add("heavy_hedging", [(count(HEDGES, paras[i]) / words[i], i) for i in candidates], 6)
    add("nested_negation", [(count(NEGATIONS, paras[i]) / words[i], i) for i in candidates], 6)
    add("long_paragraph", [(words[i], i) for i in candidates if words[i] > 250], 4)
    add("dense_terms", [(term_density(paras[i]), i) for i in candidates], 4)
    # Deterministic pseudo-random sample over all remaining candidates.
    add("sample", [((i * 7919) % 1009, i) for i in candidates], PER_WORK - len(taken))
    return sorted(taken)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 1
    cache = Path(argv[0])
    cache.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    total = 0
    rows = []
    for w in WORKS:
        paras = paragraphs(fetch(w["ebook"], cache))
        for n, (i, tag) in enumerate(select(paras), start=1):
            window = paras[i - BEFORE: i + AFTER + 1]
            pid = f"{w['key']}-{n:03d}"
            item = {
                "id": pid, "author": w["author"], "work": w["work"], "translator": w["translator"],
                "edition": w["edition"], "source_url": f"https://www.gutenberg.org/ebooks/{w['ebook']}",
                "tags": [tag], "paragraph_index": i, "paragraphs": window, "target": BEFORE,
                "target_words": len(paras[i].split()),
            }
            (OUT / f"{pid}.json").write_text(json.dumps(item, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            total += 1
        rows.append(f"| {w['author']} | {w['work']} | {w['translator']} ({w['edition']}) | "
                    f"https://www.gutenberg.org/ebooks/{w['ebook']} |")
    (OUT / "SOURCES.md").write_text(
        "# Evaluation passage sources (Principle VI)\n\n"
        "All passages are public-domain English translations from Project Gutenberg, selected deterministically by\n"
        "`eval/tools/build_passages.py` (heavy hedging, nested negation, long paragraphs, dense terms, and an even\n"
        "sample). Each passage file keeps the surrounding paragraphs as chapter context. Words are unchanged; only\n"
        "line wrapping and `_italic_` markers were removed.\n\n"
        "| Author | Work | Translator | Gutenberg |\n|---|---|---|---|\n" + "\n".join(rows) + "\n\n"
        "Fichte (Kroeger) and Hegel's *Phenomenology* (Baillie), named in research R15.1, are not available on\n"
        "Project Gutenberg in English; Wallace's translation of Hegel's *Logic* stands in for Hegel.\n",
        encoding="utf-8")
    print(f"wrote {total} passages to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
