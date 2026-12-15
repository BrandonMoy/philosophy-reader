"""What the app knows of a whole book (specs/004 research R9, data-model.md "BookMap").

Assembled locally, with no model call, from the latest ready outline of each pre-read unit of the latest confirmed
table of contents, plus the result of the optional contents pre-read. A new version only when something changed."""

from __future__ import annotations

from typing import Any

from philreader.db.repo import context as context_repo
from philreader.db.repo import documents as docs_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.db.repo import units as units_repo
from philreader.render.prompts import outline_text

MIN_UNITS = 2
MIN_READ = 3


def toc(db, document_id: str) -> list[Any]:
    """The units of the latest confirmed table of contents, in book order."""
    confirmed = docs_repo.latest_boundary_set(db, document_id, "confirmed")
    return [] if confirmed is None else list(units_repo.units_for_set(db, confirmed["id"]))


def _assemble(db, document_id: str) -> tuple[list[str], str]:
    ids, parts = [], []
    for unit in toc(db, document_id):
        preread = renderings_repo.latest_preread(db, unit["id"], status="ready")
        if preread is not None:
            ids.append(unit["id"])
            parts.append(f"## {unit['title']}\n{outline_text(preread)}")
    return ids, "\n\n".join(parts)


def refresh(db, document_id: str, *, contents_survey: str | None = None,
            survey_call_id: str | None = None) -> dict[str, Any] | None:
    """The current book map, adding a version if it is out of date. None while there is nothing to put in one.
    A survey, once made, is carried into every later version."""
    latest = context_repo.latest_book_map(db, document_id)
    if contents_survey is None and latest is not None:
        contents_survey, survey_call_id = latest["contents_survey"], latest["survey_call_id"]
    ids, text = _assemble(db, document_id)
    if not ids and contents_survey is None:
        return latest
    if latest is not None and (latest["built_from_unit_ids"], latest["text"], latest["contents_survey"]) == (
            ids, text, contents_survey):
        return latest
    return context_repo.insert_book_map(db, document_id=document_id, built_from_unit_ids=ids, text=text,
                                        contents_survey=contents_survey, survey_call_id=survey_call_id)


def material(db, document_id: str) -> dict[str, Any]:
    """What there is, and whether it is enough to say anything about the book (FR-015)."""
    units = toc(db, document_id)
    latest = context_repo.latest_book_map(db, document_id)
    read = len(_assemble(db, document_id)[0])
    survey = latest is not None and latest["contents_survey"] is not None
    total = len(units)
    return {"units_total": total, "units_read": read, "has_survey": survey,
            "available": total >= MIN_UNITS and (survey or read >= min(MIN_READ, total))}


def contents_lines(db, document_id: str, *, headings: bool) -> str:
    lines = []
    for n, unit in enumerate(toc(db, document_id), start=1):
        lines.append(f"{n}. {unit['title']}")
        if headings:
            lines += [f"   - {b['text']}" for b in units_repo.blocks_for_unit(db, unit["id"])
                      if b["kind"] == "heading"]
    return "\n".join(lines)
