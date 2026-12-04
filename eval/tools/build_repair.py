"""Build eval/repair/*.json: deliberately invalid first outputs, one per validator rule (research R10).

Run: ``uv run python eval/tools/build_repair.py``

Each item names a passage and holds an invalid rendering output for the passage's target chunk.
The runner sends it as the model's prior answer together with the validator's errors through the
``render_repair`` prompt, then grades the repaired rendering (clean share reported separately).
Rule 6 (user-edited glossary form) is not covered: the evaluation database has no reader edits.
"""

from __future__ import annotations

import json
from pathlib import Path

from philreader.render.profiles import load_profile
from philreader.segment.chunking import ChunkingConfig, chunk_block
from philreader.segment.sentences import segment

ROOT = Path(__file__).resolve().parents[2]
PASSAGES = ROOT / "eval" / "passages"
OUT = ROOT / "eval" / "repair"


def target_chunk(passage: dict, profile) -> tuple[str, list[tuple[str, str]]]:
    text = passage["paragraphs"][passage["target"]]
    spans = segment(text, profile.abbreviations)
    chunks = chunk_block(text, spans, ChunkingConfig.from_profile(profile.chunking))
    first = chunks[0]
    b = passage["target"] + 1
    sentences = [(f"s{b}.{i + 1}", text[s:e]) for i, (s, e) in enumerate(spans) if first.first <= i <= first.last]
    return f"c{b}.1", sentences


def rendered(sentences):
    return [{"id": f"r{n + 1}", "text": t, "covers": [lab]} for n, (lab, t) in enumerate(sentences)]


RULES = [
    ("r1-empty-text", "1: rendered sentence text is empty",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": [{**rendered(s)[0], "text": "  "}] + rendered(s)[1:], "terms": []}]}),
    ("r1-empty-covers", "1: rendered sentence covers nothing",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": [{**rendered(s)[0], "covers": []}] + rendered(s)[1:], "terms": []}]}),
    ("r2-cover-other-chunk", "2: covers a sentence outside the chunk",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": [{**rendered(s)[0], "covers": [s[0][0], "s1.1"]}] + rendered(s)[1:],
                               "terms": []}]}),
    ("r3-uncovered", "3: a source sentence is not covered",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": rendered(s)[:-1] if len(s) > 1 else
                               [{"id": "r1", "text": "Nothing here.", "covers": ["s0.0"]}], "terms": []}]}),
    ("r4-duplicate-ids", "4: duplicate rendered sentence ids",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": [rendered(s)[0], {**rendered(s)[0], "covers": [x[0] for x in s]}],
                               "terms": []}]}),
    ("r5-unknown-entry", "5: term names an unknown glossary entry",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": rendered(s), "terms": [
         {"entry": "g99", "rendered_sentence": "r1", "rendered": s[0][1].split()[0], "source_sentence": s[0][0],
          "source": s[0][1].split()[0]}]}]}),
    ("r5-rendered-absent", "5: rendered term string does not occur",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": rendered(s), "terms": [
         {"entry": "g1", "rendered_sentence": "r1", "rendered": "zzz-not-there", "source_sentence": s[0][0],
          "source": s[0][1].split()[0]}]}]}),
    ("r5-source-inexact", "5: source term string is not an exact match",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": rendered(s), "terms": [
         {"entry": "g1", "rendered_sentence": "r1", "rendered": s[0][1].split()[0], "source_sentence": s[0][0],
          "source": s[0][1].split()[0].upper() + "~"}]}]}),
    ("r5-unaligned-source", "5: term's source sentence is not aligned to the rendered sentence",
     lambda c, s: {"chunks": [{"chunk": c, "sentences": rendered(s), "terms": [
         {"entry": "g1", "rendered_sentence": "r1", "rendered": s[0][1].split()[0], "source_sentence": s[-1][0],
          "source": s[-1][1].split()[0]}]}]}),
    ("batch-missing-chunk", "batch: the requested chunk is missing",
     lambda c, s: {"chunks": []}),
    ("batch-unknown-chunk", "batch: an unrequested chunk label",
     lambda c, s: {"chunks": [{"chunk": "c99.1", "sentences": rendered(s), "terms": []}]}),
]


def main() -> int:
    profile = load_profile(ROOT / "profiles", "philosophy")
    passages = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PASSAGES.glob("*.json"))]
    # Use passages whose target is one chunk with at least two sentences, spread across works.
    usable = []
    for p in passages:
        label, sents = target_chunk(p, profile)
        if len(sents) >= 2 and p["target_words"] <= 250:
            usable.append((p, label, sents))
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    step = max(1, len(usable) // len(RULES))
    for n, (rid, rule, make) in enumerate(RULES):
        p, label, sents = usable[(n * step) % len(usable)]
        item = {"id": rid, "rule": rule, "passage": p["id"], "chunk": label, "output": make(label, sents)}
        (OUT / f"{rid}.json").write_text(json.dumps(item, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(RULES)} repair items to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
