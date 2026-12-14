"""Flags and retry feedback (specs/003 T008, FR-017)."""

from philreader.checks.feedback import flags_for, problem_lines, quality_record


def test_flags_derive_from_the_parts():
    assert flags_for(quality_record()) == []
    assert flags_for(quality_record(overlap=0.70, overlap_threshold=0.70)) == []
    assert flags_for(quality_record(overlap=None, waiver="very_short")) == []
    q = quality_record(overlap=0.9, overlap_threshold=0.7,
                       missing_glosses=[{"word": "colo", "source_sentence_id": "x"}],
                       violations=[{"rule": "case", "expected": "Being", "found": "being", "source_sentence_id": "x"}],
                       unreported_reading=[{"source": "wiH", "source_sentence_id": "x", "reason": "unreported"}])
    assert flags_for(q) == ["too_close", "missing_gloss", "term_changed", "unmarked_reading"]


def test_feedback_names_each_failure():
    q = quality_record(overlap=0.82, overlap_threshold=0.7, copied=["listens patiently to the way"],
                       missing_glosses=[{"word": "colo", "source_sentence_id": "x"},
                                        {"word": "facticity", "entry_id": "e1", "source_sentence_id": "x"}],
                       violations=[{"rule": "confusable", "expected": "phenomenal", "found": "phenomenological",
                                    "source_sentence_id": "x"},
                                   {"rule": "missing", "expected": "present-at-hand", "found": None,
                                    "source_sentence_id": "x"}],
                       unreported_reading=[{"source": "wiH", "source_sentence_id": "x", "reason": "unreported"}])
    text = "\n".join(problem_lines(q, {"x": "s1.2"}))
    assert "0.82" in text and "0.70" in text and "listens patiently to the way" in text
    for word in ("colo", "facticity", "phenomenal", "phenomenological", "present-at-hand", "wiH", "s1.2"):
        assert word in text
    assert "x" != text


def test_feedback_prompt_forbids_adding_content(profile):
    body = profile.prompt("render_feedback").body
    assert "{{problems}}" in body
    for word in ("examples", "critique", "content"):
        assert word in body
