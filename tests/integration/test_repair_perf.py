"""Performance goals of specs/002-source-repair plan.md (not flaky: the limits are generous multiples)."""

import time

from philreader.ingest.quality import PageText, score_document

PAGE = ("The will of the people is not the same as the will of the state. A human being who thinks about some thing "
        "must also think about the world. Dasein exists in the world alongside others and understands itself. ") * 4


def test_scoring_a_600_page_document_takes_under_five_seconds():
    pages = [PageText(i, str(i + 1), PAGE) for i in range(600)]
    started = time.perf_counter()
    result = score_document(pages)
    assert time.perf_counter() - started < 5.0
    assert result.verdict == "clean"


def test_effective_text_for_a_repaired_unit_is_fast(app_client, app, fake_client):
    from philreader.db.repo import corrections as corr
    from philreader.repair.effective import effective_block

    paragraphs = [f"Paragraph {i}. " + "A wiH of words that go on for a while. " * 6 for i in range(150)]
    doc = app_client.post("/api/documents/text", json={"title": "Big", "text": "\n\n".join(paragraphs)}).json()
    db = app.state.pr.db
    run = corr.insert_run(db, document_id=doc["document"]["id"], pages=[0], estimate={}, confirmed_at="2026-12-13T00:00:00Z")
    blocks = db.all("SELECT b.id, b.text FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id WHERE u.document_id = ?",
                    (doc["document"]["id"],))
    for b in blocks:
        s = db.one("SELECT id FROM source_sentences WHERE block_id = ? ORDER BY seq LIMIT 1", (b["id"],))
        at = b["text"].index("wiH")
        corr.insert_correction(db, run_id=run, block_id=b["id"], sentence_id=s["id"], orig_start=at, orig_end=at + 3,
                               original="wiH", replacement="will", kind="misread", confidence="confident")
    started = time.perf_counter()
    for b in blocks:
        effective_block(db, b["id"])
    assert time.perf_counter() - started < 1.0
    started = time.perf_counter()
    unit = app_client.get(f"/api/units/{doc['reading_unit_id']}")
    assert unit.status_code == 200 and len(unit.json()["rows"]) >= 150
    assert time.perf_counter() - started < 1.0
