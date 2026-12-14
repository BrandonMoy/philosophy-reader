"""Text-layer quality scoring (specs/002-source-repair R1, SC-003)."""

import time
from pathlib import Path

import pytest

from philreader.ingest import quality as q
from tests.fixtures.damage import make_case

TEXTS = Path(__file__).resolve().parents[1] / "fixtures" / "texts"

HELD_OUT = ("The mountain road wound slowly through the valley, and the travellers rested beside a small "
            "stream until the evening, when a gentle rain began to fall upon the quiet fields around them. "
            "Nobody spoke for a long while, because every one of them was thinking about the distant town.")


def clean_pages(words_per_page: int = 120) -> list[str]:
    pages = []
    for name in ("kant_critique_introduction.txt", "hegel_logic_chapter1.txt", "nietzsche_bge_chapter1.txt"):
        words = (TEXTS / name).read_text(encoding="utf-8").split()
        pages += [" ".join(words[i:i + words_per_page]) for i in range(0, len(words) - words_per_page, words_per_page)]
    return pages


def score(text: str, recurring: set[str] | None = None):
    return q.score_page(text, recurring or set())


def signals(text: str, recurring: set[str] | None = None) -> dict[str, int]:
    return {r["signal"]: r["count"] for r in score(text, recurring)[1]}


def test_each_signal_is_detected():
    assert signals("the wiH of the people")["mixed_case"] == 1
    assert signals("the hurnan being") .get("unknown_word") == 1
    assert signals("we saw the ab3ent king")["digit_in_word"] == 1
    assert signals("the ~~s?tution of lll?ood")["stray_symbol"] >= 1
    assert signals("it is itselfunderstandingly clear that")["run_together"] == 1
    assert signals("some text\n~\nmore text\n.,\nend")["speck_line"] == 2


def test_run_together_needs_known_pieces_and_length():
    assert "run_together" not in signals("an attentiontotheformal remark".replace("attentiontotheformal", "xqzvbnmwrtyplk"))
    assert signals("it follows attentiontotheformal rules")["run_together"] == 1
    # short joined words are only unknown, not run-together
    assert "run_together" not in signals("ofthe book")


def test_footnote_markers_are_counted_not_scored_as_damage():
    s, reasons, _, markers = score("as shown in the demonstration1 and the kind of thing2 here")
    assert markers == 2 and not any(r["signal"] == "digit_in_word" for r in reasons)


def test_recurring_tokens_and_foreign_words_are_never_damage():
    text = "colo diligo colo habito colo diligo diligo habito habito"
    assert signals(text)["unknown_word"] >= 2
    rec = q.recurring_tokens([text])
    assert {"colo", "diligo"} <= rec
    assert signals(text, rec) == {}
    # glossary terms count as recurring, including hyphenated parts
    assert "readiness" in q.recurring_tokens(["x"], ["Readiness-to-hand"])


def test_capitalized_names_and_hyphenated_words_are_not_unknown():
    assert signals("Zarathustra met Heidegger near Meßkirch") == {}
    assert signals("the Being-present-at-hand-along-with of things") == {}


def test_page_and_document_verdict_rules():
    P = q.PageScore
    mk = lambda v, chars=500: P(0, None, 0.0, v, chars)
    assert q.page_verdict(0.0) == "clean" and q.page_verdict(0.1) == "damaged" and q.page_verdict(0.5) == "unusable"
    assert q.document_verdict([mk("clean")] * 20) == "clean"
    assert q.document_verdict([mk("clean")] * 19 + [mk("damaged")]) == "clean"       # exactly 5%
    assert q.document_verdict([mk("clean")] * 18 + [mk("damaged")] * 2) == "damaged"
    assert q.document_verdict([mk("clean")] * 19 + [mk("unusable")]) == "damaged"
    assert q.document_verdict([mk("unusable")] * 5 + [mk("clean")] * 5) == "unusable"
    assert q.document_verdict([mk("clean", chars=3)] * 10) == "unusable"
    assert q.document_verdict([]) == "unusable"


def test_worst_pages_listed_worst_first_and_capped():
    pages = [q.PageText(i, str(i), "A clean page of ordinary words about the world and the mind. " * 4)
             for i in range(15)]
    for i in (3, 7):
        pages[i].text = "wiH hurnan ~~s?tution sorne rn1nd " * 12
    res = q.score_document(pages)
    assert res.worst_pages[:2] == [3, 7] or res.worst_pages[:2] == [7, 3]
    assert 0 not in res.worst_pages and res.verdict in ("damaged", "unusable")


def test_labeled_pages_are_at_least_95_percent_correct():
    clean = clean_pages()
    damaged = [make_case(p, seed=100 + i, rate=0.3, protected=[]).damaged for i, p in enumerate(clean)]
    recurring_c = q.recurring_tokens(clean)
    recurring_d = q.recurring_tokens(damaged)
    right = sum(q.page_verdict(q.score_page(p, recurring_c)[0]) == "clean" for p in clean)
    right += sum(q.page_verdict(q.score_page(p, recurring_d)[0]) != "clean" for p in damaged)
    total = len(clean) + len(damaged)
    assert right / total >= 0.95, f"{right}/{total}"
    assert q.page_verdict(q.score_page(HELD_OUT, set())[0]) == "clean"


def test_scoring_600_pages_is_fast():
    pages = [q.PageText(i, str(i), clean_pages(300)[i % 10]) for i in range(600)]
    t = time.perf_counter()
    q.score_document(pages)
    assert time.perf_counter() - t < 5
