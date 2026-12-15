"""Check one rendering version, store the result, and catch up a unit's stored renderings (specs/003).

No model call is made here. The live app, the catch-up pass, and the evaluation all use this module, so it
knows nothing about how a rendering was requested."""

from __future__ import annotations

import hashlib
from typing import Any

from philreader.checks import foreign, glosses, overlap, readings, terms
from philreader.checks.feedback import flags_for, quality_record
from philreader.db.repo import quality_checks as repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import settings as settings_repo
from philreader.glossary import service as glossary_service
from philreader.repair.effective import effective_block, effective_span

CHECKER_VERSION = "1"   # bump when check behaviour changes: stored renderings are then checked again
CONFUSABLES_FILE = "confusables.yaml"


class Checker:
    """What the checks of one unit need, loaded once."""

    def __init__(self, state, uc):
        self.db = state.db
        self.uc = uc
        profile = state.profile()
        path = profile.root / CONFUSABLES_FILE
        self.confusables = terms.load_confusables(path)
        self.confusables_hash = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        self.entries = glossary_service.active_entries(state.db, uc.unit["document_id"])
        self.threshold = settings_repo.overlap_threshold(state.db)

    def source(self, chunk_id: str) -> list[tuple[str, str, list[tuple[int, int]]]]:
        """``(sentence id, effective text, uncertain spans within it)`` for the row's sentences."""
        block = self.uc.block(self.uc.chunk(chunk_id)["block_id"])
        eb = effective_block(self.db, block["id"])
        out = []
        for s in self.uc.chunk_sentences(chunk_id):
            a, b = effective_span(eb, s["start"], s["end"])
            uncertain = [(max(m.start, a) - a, min(m.end, b) - a) for m in eb.marks
                         if m.kind == "uncertain" and m.status == "uncertain" and m.start < b and m.end > a]
            out.append((s["id"], eb.text[a:b], uncertain))
        return out

    def check(self, chunk_id: str, *, sentences: list[dict[str, Any]], attached: set[str],
              annotations: list[dict[str, Any]], unplaced: list[dict[str, Any]] | None = None,
              instructions_version: str | None = None, dropped_notes: int = 0) -> dict[str, Any]:
        """``sentences`` are the rendered ``{text, covers}``; ``attached`` the entry ids with a term occurrence.
        Returns the quality record with its flags."""
        uc = self.uc
        block = uc.block(uc.chunk(chunk_id)["block_id"])
        source = self.source(chunk_id)
        texts = [(sid, text) for sid, text, _ in source]
        rendering = " ".join(s["text"] for s in sentences)
        ordinary = {a["entry_id"] for a in annotations if a["kind"] == "ordinary_sense"}
        candidates = foreign.candidates(texts, uc.italics(block), self.entries)

        record = quality_record(overlap_threshold=self.threshold)
        record.update(overlap.measure(rendering, uc.block_text(block), uc.chunk_text(chunk_id), self.entries))
        record.update(glosses.check(sentences=texts, rendering=rendering, entries=self.entries, attached=attached,
                                    annotations=annotations, candidates=candidates))
        record["violations"] = terms.check(
            sentences=source, rendered=sentences, entries=self.entries, confusables=self.confusables,
            heading=block["kind"] == "heading" or terms.is_title_line(uc.block_text(block)), ordinary=ordinary)
        record["unreported_reading"] = readings.check(
            sentences=texts, rendering=rendering, reported=[a for a in annotations if a["kind"] == "reading"],
            unplaced=unplaced or [], entries=self.entries, candidates=candidates)
        record["covers_uncertain"] = any(u for _, _, u in source)
        record["dropped_notes"] = dropped_notes  # reported only; raises no flag (specs/004)
        present = {e["version_id"] for e, _, _ in glosses.entries_in(texts, self.entries)}
        record["inputs"] = {
            "source_text_sha256": uc.chunk_text_sha(chunk_id), "instructions_version": instructions_version,
            "glossary_entry_versions": sorted(present), "confusables": self.confusables_hash,
            "word_list": foreign.word_list_hash()}
        record["flags"] = flags_for(record)
        return record

    def check_version(self, chunk_id: str, version_id: str) -> dict[str, Any]:
        """Check a stored version from what was stored with it."""
        detail = renderings_repo.version_detail(self.db, version_id)
        return self.check(chunk_id, sentences=detail["sentences"], attached={t["entry_id"] for t in detail["terms"]},
                          annotations=repo.annotations(self.db, version_id))

    def store(self, version_id: str, quality: dict[str, Any]) -> None:
        """Written once per version and checker version."""
        with self.db.tx():
            if repo.get_quality(self.db, version_id, CHECKER_VERSION) is None:
                repo.insert_quality(self.db, version_id, CHECKER_VERSION, quality)


def is_stale(uc, chunk_id: str, version_text_sha: str | None) -> bool:
    """The text the version was made from differs from the chunk's current effective text."""
    chunk = uc.chunk(chunk_id)
    return (version_text_sha or chunk["text_sha256"]) != uc.chunk_text_sha(chunk_id)


def ensure_checked(state, uc, chunk_id: str, version: dict[str, Any], checker: Checker | None = None) \
        -> dict[str, Any] | None:
    """The stored result of a version (``version_detail``), checking it first if it has none and its source
    text is still current. A stale version keeps any stored result; one never checked stays unchecked."""
    found = repo.get_quality(state.db, version["id"], CHECKER_VERSION)
    if found is not None:
        return found
    if is_stale(uc, chunk_id, version.get("source_text_sha256")):
        return repo.get_quality(state.db, version["id"])
    checker = checker or Checker(state, uc)
    quality = checker.check_version(chunk_id, version["id"])
    checker.store(version["id"], quality)
    return quality


def catch_up(state, uc) -> None:
    """Check every shown version of the unit that has no result yet (FR-019)."""
    pending = []
    for chunk in uc.chunks:
        vid = chunk["shown_version_id"]
        if vid and repo.get_quality(state.db, vid, CHECKER_VERSION) is None:
            pending.append((chunk["id"], vid))
    if not pending:
        return
    checker = Checker(state, uc)
    with state.db.tx():
        for chunk_id, vid in pending:
            sha = renderings_repo.get_version_row(state.db, vid)["source_text_sha256"]
            if not is_stale(uc, chunk_id, sha):
                checker.store(vid, checker.check_version(chunk_id, vid))

