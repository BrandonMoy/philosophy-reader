"""Build eval/source_repair/*.json: seeded OCR damage over public-domain text, with answer keys (research R10).

Run: ``uv run python eval/tools/build_source_repair.py``

Each case holds the clean paragraph (``original``), the damaged paragraph, every damage item with its
correct string, and the protected strings that must never change. The damage is synthetic and the text is
public domain (see tests/fixtures/texts/SOURCES.md); nothing here is copyrighted.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.fixtures.damage import make_case  # noqa: E402

TEXTS = ROOT / "tests" / "fixtures" / "texts"
OUT = ROOT / "eval" / "source_repair"
SOURCES = ["kant_critique_introduction.txt", "hegel_logic_chapter1.txt", "nietzsche_bge_chapter1.txt"]
PARAGRAPHS_PER_TEXT = 3
RATE = 0.12


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    n = 0
    for name in SOURCES:
        paras = [p for p in (TEXTS / name).read_text(encoding="utf-8").strip().split("\n\n") if len(p.split()) >= 40]
        for i, para in enumerate(paras[1:1 + PARAGRAPHS_PER_TEXT]):
            n += 1
            case = make_case(para, seed=1000 + n, rate=RATE)
            data = {"id": f"{Path(name).stem}-{i + 1}", "source": name, "seed": 1000 + n, "rate": RATE,
                    "original": case.original, "damaged": case.damaged,
                    "items": [vars(it) for it in case.items], "protected": case.protected}
            (OUT / f"{data['id']}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {n} cases to {OUT}")


if __name__ == "__main__":
    main()
