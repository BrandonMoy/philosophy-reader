"""Seeded OCR-style damage with an answer key (specs/002-source-repair research R10).

``make_case(text, seed, rate, protected)`` takes clean public-domain text and returns a ``DamageCase``:
the damaged text, the list of damage items (each with the exact span in the damaged text, the damaged
string, and the correct string), and the protected strings that must never be changed. Deterministic
for a given seed. Nothing here is copyrighted: the input text is public domain and the damage is synthetic.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

KINDS = ("misread", "run_together", "stray_symbol", "case_flip", "marker")

# Letter confusions typical of OCR: (clean, damaged)
_CONFUSIONS = [("m", "rn"), ("rn", "m"), ("l", "1"), ("I", "l"), ("h", "li"), ("cl", "d"), ("w", "vv"), ("e", "c")]

PROTECTED_DEFAULT = ["[In-sein]", "[Inheit]", "colo", "diligo", "Being-present-at-hand-along-with", "ἀλήθεια"]


@dataclass
class DamageItem:
    start: int           # span in the damaged text
    end: int
    damaged: str
    correct: str
    kind: str


@dataclass
class DamageCase:
    original: str
    damaged: str
    items: list[DamageItem] = field(default_factory=list)
    protected: list[str] = field(default_factory=list)

    def corrected(self) -> str:
        """Apply the answer key to the damaged text (must give back the original)."""
        out, pos = [], 0
        for it in sorted(self.items, key=lambda i: i.start):
            out.append(self.damaged[pos:it.start])
            out.append(it.correct)
            pos = it.end
        out.append(self.damaged[pos:])
        return "".join(out)


_TOKEN = re.compile(r"[A-Za-z]{4,}")


_CARRIER = "The word {} stays as written."


def _insert_protected(text: str, protected: list[str], rng: random.Random) -> str:
    sentences = re.split(r"(?<=[.!?]) ", text)
    for p in protected:
        if len(sentences) < 2:
            sentences.append(_CARRIER.format(p))
            continue
        i = rng.randrange(1, len(sentences))
        sentences.insert(i, _CARRIER.format(p))
    return " ".join(sentences)


def make_case(text: str, seed: int = 1, rate: float = 0.06, protected: list[str] | None = None) -> DamageCase:
    rng = random.Random(seed)
    protected = list(PROTECTED_DEFAULT if protected is None else protected)
    base = _insert_protected(text, protected, rng)
    # The carrier sentences are test scaffolding and read like an instruction, so no damage goes in them.
    protected_spans = [(m.start(), m.end()) for p in protected
                       for m in re.finditer(re.escape(_CARRIER.format(p)), base)]

    def in_protected(a: int, b: int) -> bool:
        return any(a < pe and b > ps for ps, pe in protected_spans)

    candidates = [m for m in _TOKEN.finditer(base) if not in_protected(m.start(), m.end())]
    rng.shuffle(candidates)
    wanted = max(1, int(len(candidates) * rate))
    chosen = sorted(candidates[:wanted], key=lambda m: m.start())
    pieces: list[str] = []
    items: list[DamageItem] = []
    pos = 0
    out_len = 0
    last_end = -1
    for m in chosen:
        if m.start() < last_end + 2:
            continue
        word = m.group()
        kind = rng.choice(KINDS)
        damaged, correct = word, word
        if kind == "misread":
            for clean, bad in rng.sample(_CONFUSIONS, len(_CONFUSIONS)):
                if clean in word and bad != clean:
                    damaged = word.replace(clean, bad, 1)
                    break
        elif kind == "case_flip" and "ll" in word:
            damaged = word.replace("ll", "H", 1)
        elif kind == "stray_symbol" and len(word) >= 5:
            k = rng.randrange(2, len(word) - 1)
            damaged = word[:k] + rng.choice("~?|") + word[k:]
        elif kind == "marker":
            damaged = word + str(rng.randrange(1, 9))
        elif kind == "run_together":
            nxt = re.match(r" ([a-z]{3,})\b", base[m.end():])
            if nxt and not in_protected(m.end(), m.end() + 1 + len(nxt.group(1))):
                gap = base[pos:m.start()]
                pieces.append(gap)
                out_len += len(gap)
                damaged = word + nxt.group(1)
                correct = word + " " + nxt.group(1)
                items.append(DamageItem(out_len, out_len + len(damaged), damaged, correct, "run_together"))
                pieces.append(damaged)
                out_len += len(damaged)
                pos = m.end() + 1 + len(nxt.group(1))
                last_end = pos
                continue
        if damaged == word:
            continue
        gap = base[pos:m.start()]
        pieces.append(gap)
        out_len += len(gap)
        items.append(DamageItem(out_len, out_len + len(damaged), damaged, correct, kind))
        pieces.append(damaged)
        out_len += len(damaged)
        pos = m.end()
        last_end = pos
    pieces.append(base[pos:])
    return DamageCase(original=base, damaged="".join(pieces), items=items, protected=protected)
