"""The fields a shown version gains for the reading view: check flags, readings, ambiguity notes, and the
glosses to draw (specs/003 contracts/http-api.md)."""

from __future__ import annotations

from typing import Any

from philreader.checks.glosses import first_per_paragraph
from philreader.checks.run import Checker, ensure_checked
from philreader.db.repo import quality_checks as repo
from philreader.db.repo import renderings as renderings_repo


def _glosses(detail: dict[str, Any], annotations: list[dict[str, Any]],
             entries: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Glossary terms take the gloss the glossary has now; foreign words take the model's. In reading order."""
    order = {s["id"]: i for i, s in enumerate(detail["sentences"])}
    ordinary = {a["entry_id"] for a in annotations if a["kind"] == "ordinary_sense"}
    found = []
    spans: dict[str, list[tuple[int, int]]] = {}
    for t in detail["terms"]:
        e = entries.get(t["entry_id"])
        if e is None or not (e["gloss"] or "").strip() or e["entry_id"] in ordinary:
            continue
        spans.setdefault(t["rendered_sentence_id"], []).append((t["r_start"], t["r_end"]))
        found.append({"rendered_sentence_id": t["rendered_sentence_id"], "r_start": t["r_start"],
                      "r_end": t["r_end"], "text": e["gloss"], "key": "entry:" + e["entry_id"],
                      "source": "glossary_user" if e["origin"] == "user" else "glossary_ai"})
    for a in annotations:
        rid = a["rendered_sentence_id"]
        if a["kind"] != "gloss" or any(s < a["r_end"] and a["r_start"] < f for s, f in spans.get(rid, [])):
            continue
        found.append({"rendered_sentence_id": rid, "r_start": a["r_start"], "r_end": a["r_end"],
                      "text": a["gloss"], "key": "word:" + a["word"].casefold(), "source": "model"})
    found.sort(key=lambda g: (order.get(g["rendered_sentence_id"], 0), g["r_start"]))
    return found


def add_view_fields(state, uc, chunk_id: str, detail: dict[str, Any], *, seen: set[str] | None = None,
                    checker: Checker | None = None) -> None:
    """Call before stale rows have their terms cleared, so those rows keep their glossary glosses.

    ``seen`` holds the gloss keys of the paragraph's earlier rows; without it they are looked up."""
    checker = checker or Checker(state, uc)
    quality = ensure_checked(state, uc, chunk_id, detail, checker)
    detail["quality"] = {"flags": (quality or {}).get("flags", []), "checked": quality is not None}
    annotations = repo.annotations(state.db, detail["id"])
    detail["readings"] = [
        {"rendered_sentence_id": a["rendered_sentence_id"], "r_start": a["r_start"], "r_end": a["r_end"],
         "source": a["word"], "read_as": a["gloss"]} for a in annotations if a["kind"] == "reading"]
    detail["ambiguities"] = [
        {"rendered_sentence_id": a["rendered_sentence_id"], "r_start": a["r_start"], "r_end": a["r_end"],
         "note": a["gloss"]} for a in annotations if a["kind"] == "ambiguity"]
    entries = {e["entry_id"]: e for e in checker.entries}
    if seen is None:
        seen = _earlier_keys(state, uc, chunk_id, entries)
    detail["glosses"] = first_per_paragraph(_glosses(detail, annotations, entries), seen)


def _earlier_keys(state, uc, chunk_id: str, entries: dict[str, dict[str, Any]]) -> set[str]:
    seen: set[str] = set()
    chunk = uc.chunk(chunk_id)
    for sibling in uc.block_chunks(chunk["block_id"]):
        if sibling["seq"] >= chunk["seq"]:
            continue
        row = state.db.one("SELECT shown_version_id FROM chunks WHERE id = ?", (sibling["id"],))
        if row and row["shown_version_id"]:
            detail = renderings_repo.version_detail(state.db, row["shown_version_id"])
            first_per_paragraph(_glosses(detail, repo.annotations(state.db, detail["id"]), entries), seen)
    return seen
