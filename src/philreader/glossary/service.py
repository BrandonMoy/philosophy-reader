"""Per-document glossary with user-wins precedence (FR-018/019, Principle V; data-model.md rules 1-4).

1. The current version of an entry is the one with the highest ``seq``.
2. The pre-read merge may add a version only when the entry is new or its current version has
   ``origin = ai``. Candidates for a key whose current version is the reader's stay only in
   ``PrereadVersion.glossary_candidates``.
3. A reader's ``removed`` tombstone also blocks automatic re-adding.
4. Only ``active`` versions are supplied to rendering.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from philreader.db.connection import Database
from philreader.db.repo import glossary as repo
from philreader.render.terms import select_relevant

_WS_RE = re.compile(r"\s+")
KINDS = ("term", "special_sense", "foreign")
MAX_CONFUSABLE = 80


def normalize_key(term: str) -> str:
    return _WS_RE.sub(" ", unicodedata.normalize("NFC", term).casefold().strip())


def _clean_forms(forms: Any, term: str) -> list[str]:
    out: list[str] = []
    for f in forms if isinstance(forms, list) else []:
        if isinstance(f, str) and f.strip() and unicodedata.normalize("NFC", f.strip()) not in out:
            out.append(unicodedata.normalize("NFC", f.strip()))
    if not out:
        out = [unicodedata.normalize("NFC", term.strip())]
    return out


def _clean_confusables(words: Any) -> list[str]:
    out: list[str] = []
    for w in words if isinstance(words, list) else []:
        w = unicodedata.normalize("NFC", w.strip()) if isinstance(w, str) else ""
        if len(w) > MAX_CONFUSABLE:
            raise ValueError(f"a word that must not replace a term is longer than {MAX_CONFUSABLE} characters")
        if w and w not in out:
            out.append(w)
    return out


def _entry_dict(entry_id: str, key: str, v: dict[str, Any]) -> dict[str, Any]:
    return {"entry_id": entry_id, "version_id": v["id"], "key": key, "term": v["term"], "rendered_as": v["rendered_as"],
            "gloss": v["gloss"], "surface_forms": v["surface_forms"], "origin": v["origin"], "state": v["state"],
            "seq": v["seq"], "kind": v["kind"], "confusable_with": v["confusable_with"]}


def merge_candidates(db: Database, document_id: str, candidates: list[Any], call_id: str | None) -> list[str]:
    """Apply pre-read glossary candidates under the precedence rules. Returns changed entry ids."""
    grouped: dict[str, dict[str, Any]] = {}
    for c in candidates or []:
        if not isinstance(c, dict) or not isinstance(c.get("term"), str) or not c["term"].strip():
            continue
        key = normalize_key(c["term"])
        forms = _clean_forms(c.get("surface_forms"), c["term"])
        if key in grouped:
            g = grouped[key]
            g["surface_forms"] += [f for f in forms if f not in g["surface_forms"]]
            continue
        grouped[key] = {
            "term": unicodedata.normalize("NFC", c["term"].strip()),
            "surface_forms": forms,
            "rendered_as": unicodedata.normalize("NFC", (c.get("rendered_as") or c["term"]).strip()),
            "gloss": (c.get("gloss") or "").strip(),
            "kind": c.get("kind") if c.get("kind") in KINDS else "term",
        }
    changed: list[str] = []
    with db.tx():
        for key, cand in grouped.items():
            entry = repo.find_entry(db, document_id, key)
            if entry is None:
                eid = repo.insert_entry(db, document_id, key)
            else:
                eid = entry["id"]
                cur = repo.current_version(db, eid)
                if cur is not None and cur["origin"] == "user":
                    continue  # rules 2 and 3: the reader's version (or tombstone) wins
                if cur is not None and cur["state"] == "active" \
                        and all(cur[k] == cand[k] for k in ("term", "surface_forms", "rendered_as", "gloss", "kind")):
                    continue
            repo.insert_version(db, entry_id=eid, origin="ai", state="active", source_call_id=call_id, **cand)
            changed.append(eid)
    return changed


def create_entry(db: Database, document_id: str, *, term: str, gloss: str, rendered_as: str | None = None,
                 surface_forms: list[str] | None = None, kind: str = "term",
                 confusable_with: list[str] | None = None) -> str:
    term = unicodedata.normalize("NFC", term.strip())
    if not term:
        raise ValueError("A glossary entry needs a term.")
    key = normalize_key(term)
    with db.tx():
        entry = repo.find_entry(db, document_id, key)
        eid = entry["id"] if entry else repo.insert_entry(db, document_id, key)
        repo.insert_version(db, entry_id=eid, term=term, surface_forms=_clean_forms(surface_forms, term),
                            rendered_as=(rendered_as or term).strip(), gloss=gloss.strip(), origin="user",
                            state="active", kind=kind, confusable_with=_clean_confusables(confusable_with))
    return eid


def edit_entry(db: Database, entry_id: str, **fields: Any) -> str:
    cur = repo.current_version(db, entry_id)
    if cur is None:
        raise KeyError(entry_id)
    values = {k: cur[k] for k in ("term", "surface_forms", "rendered_as", "gloss", "kind", "confusable_with")}
    for k, v in fields.items():
        if v is None or k not in values:
            continue
        if k == "surface_forms":
            v = _clean_forms(v, fields.get("term") or cur["term"])
        elif k == "confusable_with":
            v = _clean_confusables(v)
        elif isinstance(v, str):
            v = unicodedata.normalize("NFC", v.strip())
            if k in ("term", "rendered_as") and not v:
                raise ValueError(f"{k} cannot be empty")
        values[k] = v
    return repo.insert_version(db, entry_id=entry_id, origin="user", state="active", **values)


def remove_entry(db: Database, entry_id: str) -> str:
    cur = repo.current_version(db, entry_id)
    if cur is None:
        raise KeyError(entry_id)
    return repo.insert_version(db, entry_id=entry_id, term=cur["term"], surface_forms=cur["surface_forms"],
                               rendered_as=cur["rendered_as"], gloss=cur["gloss"], origin="user", state="removed",
                               kind=cur["kind"], confusable_with=cur["confusable_with"])


def current_entries(db: Database, document_id: str) -> list[dict[str, Any]]:
    return [_entry_dict(e["entry_id"], e["key"], e) for e in repo.entries_with_current(db, document_id)]


def active_entries(db: Database, document_id: str) -> list[dict[str, Any]]:
    return [e for e in current_entries(db, document_id) if e["state"] == "active"]


def user_entries(db: Database, document_id: str) -> list[dict[str, Any]]:
    return [e for e in active_entries(db, document_id) if e["origin"] == "user"]


def relevant_entries(db: Database, document_id: str, texts: list[str]) -> list[dict[str, Any]]:
    return select_relevant(active_entries(db, document_id), texts)
