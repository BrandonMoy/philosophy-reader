"""Reader edits (FR-030, FR-031): sentence-by-sentence edits become a new user-authored version.

Coverage is copied from each edited sentence, so alignment stays valid. Term occurrences in an
edited sentence are kept only where their rendered string still occurs; others are dropped.
"""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo


class EditRejected(ValueError):
    pass


def create_user_version(db: Database, chunk_id: str, based_on_version_id: str,
                        sentence_edits: list[dict[str, Any]]) -> dict[str, Any]:
    base_row = renderings_repo.get_version_row(db, based_on_version_id)
    if base_row is None or base_row["chunk_id"] != chunk_id:
        raise EditRejected("The version to edit does not belong to this row.")
    base = renderings_repo.version_detail(db, based_on_version_id)
    edits = {}
    ids = {s["id"] for s in base["sentences"]}
    for e in sentence_edits:
        rid, text = e.get("rendered_sentence_id"), e.get("text")
        if rid not in ids:
            raise EditRejected(f"Unknown rendered sentence {rid!r}.")
        if not isinstance(text, str) or not text.strip():
            raise EditRejected("An edit cannot empty a sentence; every sentence must keep its text so alignment "
                               "stays valid.")
        edits[rid] = text.strip()
    sentences = []
    for s in base["sentences"]:
        if s["id"] in edits and edits[s["id"]] != s["text"]:
            sentences.append({"text": edits[s["id"]], "covers": s["covers"], "author": "user"})
        else:
            sentences.append({"text": s["text"], "covers": s["covers"], "author": s["author"]})
    if all(a["text"] == b["text"] for a, b in zip(sentences, base["sentences"])):
        raise EditRejected("Nothing was changed.")
    index = {s["id"]: i for i, s in enumerate(base["sentences"])}
    terms = []
    used: dict[int, list[tuple[int, int]]] = {}
    for t in base["terms"]:
        i = index[t["rendered_sentence_id"]]
        old_text = base["sentences"][i]["text"]
        new_text = sentences[i]["text"]
        word = old_text[t["r_start"]:t["r_end"]]
        if new_text == old_text:
            start = t["r_start"]
        else:
            start, pos = -1, 0
            while True:
                k = new_text.find(word, pos)
                if k < 0:
                    break
                if (k, k + len(word)) not in used.get(i, []):
                    start = k
                    break
                pos = k + 1
            if start < 0:
                continue  # the term's rendered string no longer occurs: drop the occurrence
        used.setdefault(i, []).append((start, start + len(word)))
        terms.append({"entry_id": t["entry_id"], "entry_version_id": t["entry_version_id"], "sentence_index": i,
                      "r_start": start, "r_end": start + len(word), "source_sentence_id": t["source_sentence_id"],
                      "s_start": t["s_start"], "s_end": t["s_end"]})
    annotations = _carried_annotations(db, base, sentences, index)
    with db.tx():
        v = renderings_repo.insert_rendering_version(
            db, chunk_id=chunk_id, author="user", request={"kind": "edit"}, sentences=sentences,
            preread_version_id=base["preread_version_id"], provenance_call_id=None,
            based_on_version_id=based_on_version_id, terms=terms, annotations=annotations,
            role_in_paragraph=base["role_in_paragraph"], notes=base["notes"],
            source_text_sha256=base.get("source_text_sha256"))
        chunks_repo.mark_ready(db, chunk_id, v["id"])
    return v


def _carried_annotations(db: Database, base: dict[str, Any], sentences: list[dict[str, Any]],
                         index: dict[str, int]) -> list[dict[str, Any]]:
    """Glosses, readings, and notes stay where their words still occur; declarations always stay."""
    out = []
    used: set[tuple[int, str, int]] = set()
    for a in quality_repo.annotations(db, base["id"]):
        rid = a.pop("rendered_sentence_id")
        if rid is not None:
            i = index[rid]
            old_text, new_text = base["sentences"][i]["text"], sentences[i]["text"]
            start = a["r_start"]
            if new_text != old_text:
                word = old_text[a["r_start"]:a["r_end"]]
                start = new_text.find(word)
                while start >= 0 and (i, a["kind"], start) in used:
                    start = new_text.find(word, start + 1)
                if start < 0:
                    continue
                a["r_start"], a["r_end"] = start, start + len(word)
            used.add((i, a["kind"], start))
            a["sentence_index"] = i
        out.append(a)
    return out
