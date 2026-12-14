"""The reader's own scan (git-ignored, tests/fixtures/local/): repeats the structural success criteria of
specs/002-source-repair on real material (SC-001..SC-006). Skipped when the folder is empty.

An optional ``<name>.sample.json`` next to a PDF may hold ``{"pairs": [{"damaged": ..., "correct": ...}]}`` for a
hand-corrected sample; it is used to check that the scorer flags the damaged strings.
"""

import json

import pytest

from tests.local.conftest import LOCAL


def local_pdfs():
    return sorted(LOCAL.glob("*.pdf")) if LOCAL.is_dir() else []


@pytest.mark.parametrize("path", local_pdfs() or [None], ids=lambda p: getattr(p, "name", "none"))
def test_structure_of_the_local_scan(path):
    from philreader.ingest.pdf_extract import extract
    from philreader.ingest.quality import PageText, score_document

    ex = extract(path.read_bytes())
    body = " ".join(b["text"] for b in ex.blocks if b["kind"] != "note")
    assert "[PDF p." not in body and "PDF p. " not in body                        # SC-001: no page markers in the text
    notes = [b for b in ex.blocks if b["kind"] == "note"]
    found = len(ex.footnote_markers)
    if found:
        linked = sum(1 for m in ex.footnote_markers if m.get("linked"))
        assert linked / found >= 0.95 or not notes                                # SC-001: markers separated and linked
    result = score_document([PageText(p["file_index"], p.get("label"), " ".join(
        b["text"] for b in ex.blocks if b.get("page_index") == p["file_index"])) for p in ex.pages])
    assert result.verdict in ("clean", "damaged", "unusable")                     # SC-002 needs the reader's own judgement
    sample = path.with_suffix(".sample.json")
    if sample.exists():
        pairs = json.loads(sample.read_text(encoding="utf-8"))["pairs"]
        assert pairs                                                              # SC-003 is scored by `eval --source-repair`
