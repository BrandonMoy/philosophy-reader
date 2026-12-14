"""Text-layer quality scoring (specs/002-source-repair research R1).

Local and free: no model call, no network. Each page gets a weighted bad-token rate from a few
signals; pages and the document are then classified clean / damaged / unusable. The word list only
raises a page's score slightly (it is a scoring aid, not a dictionary), and tokens that recur in the
document, or are glossary terms, are assumed to be genuine coinages or foreign words and never count
as unknown.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

SCORER_VERSION = "1.0.0"

# --- thresholds (initial values; calibrated on the fixture set, SC-003) ---------------------------
CLEAN_BELOW = 0.02          # page score under this: clean
UNUSABLE_ABOVE = 0.25       # page score over this: unusable (between: damaged)
DOC_UNUSABLE_PAGE_SHARE = 0.40
DOC_DAMAGED_PAGE_SHARE = 0.05
DOC_MIN_CHARS_PER_PAGE = 20
DOC_NO_TEXT_SHARE = 0.80
RECURRING_MIN = 3           # a token seen this often in the document is a coinage / foreign word
RUN_TOGETHER_MIN_LEN = 16
UNKNOWN_MIN_LEN = 4
WORST_PAGES = 10
WEIGHTS = {"unknown_word": 0.1, "mixed_case": 1.0, "digit_in_word": 1.0, "stray_symbol": 1.0,
           "run_together": 1.0, "speck_line": 1.0}

_WORDLIST = Path(__file__).with_name("wordlist.txt")
_EDGE = re.compile(r"^[^\w]+|[^\w]+$")
_MIXED = re.compile(r"[a-z][A-Z]")
_DIGIT_IN = re.compile(r"[A-Za-z]\d|\d[A-Za-z]")
_FOOTMARK = re.compile(r"^[A-Za-z]{2,}[.,;:]?\d{1,2}$|^[A-Za-z]{3,}[.,;:]\d?$")
_STRAY = re.compile(r"[A-Za-z][~?|^<>\\][A-Za-z]|~")
_ALPHA = re.compile(r"^[a-z]+$")
_JUNK = re.compile(r"[~|^`<>\[\]{}\\/?!]{2,}")

SIGNALS = tuple(WEIGHTS)
_SHORT = frozenset("a i to of in is it on at by or as an be he we no so do if my up us".split())


@lru_cache(maxsize=1)
def wordlist() -> frozenset[str]:
    return frozenset(w.strip().lower() for w in _WORDLIST.read_text(encoding="utf-8").splitlines() if w.strip())


@dataclass
class PageText:
    file_index: int
    label: str | None
    text: str


@dataclass
class PageScore:
    file_index: int
    label: str | None
    score: float
    verdict: str
    chars: int
    reasons: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"file_index": self.file_index, "label": self.label, "score": round(self.score, 4),
                "verdict": self.verdict, "reasons": self.reasons}


@dataclass
class QualityResult:
    verdict: str
    pages: list[PageScore]
    worst_pages: list[int]
    footnote_markers_found: int = 0


def _tokens(text: str) -> list[str]:
    out = []
    for raw in text.split():
        tok = _EDGE.sub("", raw)
        if tok:
            out.append(tok)
        elif _JUNK.fullmatch(raw):
            out.append(raw)          # a token made only of scanner junk still counts as a (bad) token
    return out


def _norm(tok: str) -> str:
    return tok.lower().removesuffix("'s").removesuffix("’s")


def is_known(word: str, words: frozenset[str] | None = None) -> bool:
    words = words or wordlist()
    w = word.lower()
    return w in words or (w.endswith("s") and w[:-1] in words) or (w.endswith("ed") and w[:-1] in words) \
        or (w.endswith("ly") and w[:-2] in words) or (w.endswith("ing") and (w[:-3] in words or w[:-3] + "e" in words))


@lru_cache(maxsize=50_000)
def _segments(word: str) -> bool:
    """True when ``word`` splits into two or more known words (each at least 3 letters)."""
    words = wordlist()
    n = len(word)
    best = [None] * (n + 1)  # best[i]: minimal number of pieces covering word[:i]
    best[0] = 0
    for i in range(1, n + 1):
        for j in range(max(0, i - 15), i - 1):
            piece = word[j:i]
            if best[j] is not None and (i - j >= 3 or piece in _SHORT) and is_known(piece, words):
                c = best[j] + 1
                if best[i] is None or c < best[i]:
                    best[i] = c
    return best[n] is not None and best[n] >= 2


def recurring_tokens(texts: Iterable[str], glossary_terms: Iterable[str] = ()) -> set[str]:
    counts: Counter[str] = Counter()
    for t in texts:
        counts.update(_norm(tok) for tok in _tokens(t))
    out = {w for w, n in counts.items() if n >= RECURRING_MIN}
    for term in glossary_terms:
        for part in re.split(r"[\s-]+", term.lower()):
            if part:
                out.add(part)
    return out


def score_page(text: str, recurring: set[str]) -> tuple[float, list[dict[str, Any]], int, int]:
    """Return (score, reasons, token_count, footnote_markers_seen)."""
    words = wordlist()
    toks = _tokens(text)
    counts: Counter[str] = Counter()
    markers = 0
    for line in text.splitlines():
        s = line.strip()
        if s and len(s) <= 2 and not any(ch.isalnum() for ch in s):
            counts["speck_line"] += 1
    for tok in toks:
        if _FOOTMARK.match(tok) and (tok[-1].isdigit() or tok[-1] in ".,;:"):
            core = re.sub(r"[.,;:]?\d{0,2}$", "", tok)
            if core and is_known(core, words) and tok[-1].isdigit():
                markers += 1
                continue
        if _STRAY.search(tok) or _JUNK.fullmatch(tok):
            counts["stray_symbol"] += 1
            continue
        if _DIGIT_IN.search(tok):
            counts["digit_in_word"] += 1
            continue
        if _MIXED.search(tok):
            counts["mixed_case"] += 1
            continue
        low = _norm(tok)
        if not _ALPHA.match(low) or low in recurring:
            continue
        if len(low) >= RUN_TOGETHER_MIN_LEN and not is_known(low, words) and _segments(low):
            counts["run_together"] += 1
        elif tok[0].islower() and len(low) >= UNKNOWN_MIN_LEN and not is_known(low, words):
            counts["unknown_word"] += 1
    bad = sum(WEIGHTS[s] * n for s, n in counts.items())
    score = bad / max(1, len(toks))
    reasons = [{"signal": s, "count": n} for s, n in counts.most_common() if n]
    return score, reasons, len(toks), markers


def page_verdict(score: float) -> str:
    return "clean" if score < CLEAN_BELOW else ("damaged" if score <= UNUSABLE_ABOVE else "unusable")


def document_verdict(pages: list[PageScore]) -> str:
    if not pages:
        return "unusable"
    n = len(pages)
    if sum(1 for p in pages if p.chars < DOC_MIN_CHARS_PER_PAGE) > DOC_NO_TEXT_SHARE * n:
        return "unusable"
    if sum(1 for p in pages if p.verdict == "unusable") > DOC_UNUSABLE_PAGE_SHARE * n:
        return "unusable"
    if any(p.verdict == "unusable" for p in pages) or sum(1 for p in pages if p.verdict == "damaged") > DOC_DAMAGED_PAGE_SHARE * n:
        return "damaged"
    return "clean"


def score_document(pages: list[PageText], glossary_terms: Iterable[str] = ()) -> QualityResult:
    recurring = recurring_tokens((p.text for p in pages), glossary_terms)
    scored: list[PageScore] = []
    markers = 0
    for p in pages:
        score, reasons, _, m = score_page(p.text, recurring)
        markers += m
        scored.append(PageScore(p.file_index, p.label, score, page_verdict(score), len(p.text.strip()), reasons))
    worst = [p.file_index for p in sorted(scored, key=lambda p: (-p.score, p.file_index))
             if p.verdict != "clean"][:WORST_PAGES]
    return QualityResult(document_verdict(scored), scored, worst, markers)


# --- documents -------------------------------------------------------------------------------------

def page_texts(db, document_id: str) -> tuple[str | None, list[PageText]]:
    """Text of each page from the latest extraction (blocks split at their page breaks)."""
    from philreader.db.repo import documents as docs_repo

    ext = docs_repo.latest_extraction(db, document_id)
    if ext is None:
        return None, []
    labels = {p["file_index"]: p["printed_label"] for p in docs_repo.pages_for(db, document_id)}
    by_page: dict[int, list[str]] = {i: [] for i in labels} or {0: []}
    for b in docs_repo.extracted_blocks(db, ext["id"]):
        text, start, cur = b["text"], 0, b["page_index"] or 0
        for br in sorted(b["page_breaks"], key=lambda x: x["offset"]):
            by_page.setdefault(cur, []).append(text[start:br["offset"]])
            start, cur = br["offset"], br["page_index"]
        by_page.setdefault(cur, []).append(text[start:])
    return ext["id"], [PageText(i, labels.get(i), "\n".join(parts)) for i, parts in sorted(by_page.items())]


def structure_counts(db, document_id: str, markers_found: int) -> dict[str, int]:
    from philreader.db.repo import documents as docs_repo

    ext = docs_repo.latest_extraction(db, document_id)
    labels = {p["file_index"]: p["printed_label"] for p in docs_repo.pages_for(db, document_id)}
    paras = [b for b in docs_repo.extracted_blocks(db, ext["id"]) if b["kind"] == "paragraph"] if ext else []
    printed = sum(1 for b in paras if labels.get(b["page_index"] or 0))
    from philreader.db.connection import loads

    recorded = loads(ext["footnote_markers"], []) if ext else []
    if recorded or ext and not ext["extractor_version"].startswith("philreader-extract 1.1"):
        linked = sum(1 for m in recorded if m.get("linked"))
        markers_found = len(recorded)
        return {"footnote_markers_found": markers_found, "linked": linked, "unlinked": markers_found - linked,
                "printed_page_paragraphs": printed, "total_paragraphs": len(paras)}
    return {"footnote_markers_found": markers_found, "linked": 0, "unlinked": markers_found,
            "printed_page_paragraphs": printed, "total_paragraphs": len(paras)}


def glossary_terms(db, document_id: str) -> list[str]:
    rows = db.all(
        """SELECT v.term, v.surface_forms FROM glossary_entries e JOIN glossary_entry_versions v ON v.entry_id = e.id
           WHERE e.document_id = ? AND v.state = 'active'""", (document_id,))
    from philreader.db.connection import loads

    out: list[str] = []
    for r in rows:
        out.append(r["term"])
        out.extend(loads(r["surface_forms"], []))
    return out


def ensure_quality_report(db, document_id: str) -> dict[str, Any] | None:
    """The current report for a document, scoring it first when it has none (no model call)."""
    from philreader.db.repo import quality as quality_repo

    ext_id, pages = page_texts(db, document_id)
    if ext_id is None:
        return None
    current = quality_repo.latest_report(db, document_id)
    if current and current["extraction_id"] == ext_id and current["scorer_version"] == SCORER_VERSION:
        return current
    result = score_document(pages, glossary_terms(db, document_id))
    quality_repo.insert_report(
        db, document_id=document_id, extraction_id=ext_id, scorer_version=SCORER_VERSION, verdict=result.verdict,
        pages=[p.as_dict() for p in result.pages], worst_pages=result.worst_pages,
        structure=structure_counts(db, document_id, result.footnote_markers_found))
    return quality_repo.latest_report(db, document_id)
