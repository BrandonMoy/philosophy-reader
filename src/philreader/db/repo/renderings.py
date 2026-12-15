"""Pre-reads, rendering versions (+ sentences, alignment, term occurrences), background notes,
render jobs, and self-checks. All append-only except the documented one-shot finalization and
render-job status."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, new_id, now_iso
from philreader.db.repo import notes as notes_repo
from philreader.db.repo import quality_checks as quality_repo


# --- pre-read ---------------------------------------------------------------------------------

def insert_preread(db: Database, *, reading_unit_id: str, outline: list, glossary_candidates: list,
                   provenance_call_id: str | None, status: str = "streaming",
                   role_notes: dict | None = None, background_flags: dict | None = None) -> str:
    pid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO preread_versions (id, reading_unit_id, outline, role_notes, background_flags,
                   glossary_candidates, status, provenance_call_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (pid, reading_unit_id, dumps(outline), dumps(role_notes or {}), dumps(background_flags or {}),
             dumps(glossary_candidates), status, provenance_call_id, now_iso()),
        )
    return pid


def finalize_preread(db: Database, preread_id: str, *, status: str, role_notes: dict,
                     background_flags: dict, provenance_call_id: str | None) -> None:
    with db.tx() as conn:
        conn.execute(
            """UPDATE preread_versions SET role_notes = ?, background_flags = ?, status = ?,
                   provenance_call_id = ? WHERE id = ?""",
            (dumps(role_notes), dumps(background_flags), status, provenance_call_id, preread_id),
        )


def preread_dict(row) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    for k, default in (("outline", []), ("role_notes", {}), ("background_flags", {}), ("glossary_candidates", [])):
        d[k] = loads(d[k], default)
    return d


def latest_preread(db: Database, unit_id: str, status: str | None = None) -> dict[str, Any] | None:
    if status:
        row = db.one(
            """SELECT * FROM preread_versions WHERE reading_unit_id = ? AND status = ?
               ORDER BY created_at DESC, id DESC LIMIT 1""", (unit_id, status))
    else:
        row = db.one(
            "SELECT * FROM preread_versions WHERE reading_unit_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
            (unit_id,))
    return preread_dict(row)


def get_preread(db: Database, preread_id: str) -> dict[str, Any] | None:
    return preread_dict(db.one("SELECT * FROM preread_versions WHERE id = ?", (preread_id,)))


# --- rendering versions -----------------------------------------------------------------------

def next_version_seq(db: Database, chunk_id: str) -> int:
    row = db.one("SELECT COALESCE(MAX(seq), 0) AS m FROM rendering_versions WHERE chunk_id = ?", (chunk_id,))
    return int(row["m"]) + 1


def insert_rendering_version(db: Database, *, chunk_id: str, author: str, request: dict,
                             sentences: list[dict[str, Any]], preread_version_id: str | None,
                             provenance_call_id: str | None, based_on_version_id: str | None = None,
                             terms: list[dict[str, Any]] | None = None,
                             source_text_sha256: str | None = None,
                             annotations: list[dict[str, Any]] | None = None,
                             role_in_paragraph: str | None = None,
                             notes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Insert one validated version in a single transaction.

    ``sentences``: ``[{text, author, covers: [source_sentence_id, ...]}]`` in display order.
    ``terms``: ``[{entry_id, entry_version_id, sentence_index, r_start, r_end, source_sentence_id,
    s_start, s_end}]`` where ``sentence_index`` points into ``sentences``.
    """
    version_id = new_id()
    ts = now_iso()
    text = " ".join(s["text"] for s in sentences)
    with db.tx() as conn:
        seq = next_version_seq(db, chunk_id)
        conn.execute(
            """INSERT INTO rendering_versions (id, chunk_id, seq, author, based_on_version_id, request, text,
                   preread_version_id, provenance_call_id, validated_at, created_at, source_text_sha256,
                   role_in_paragraph)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (version_id, chunk_id, seq, author, based_on_version_id, dumps(request), text,
             preread_version_id, provenance_call_id, ts, ts, source_text_sha256, role_in_paragraph),
        )
        sentence_ids = []
        for i, s in enumerate(sentences):
            sid = new_id()
            sentence_ids.append(sid)
            conn.execute(
                """INSERT INTO rendered_sentences (id, rendering_version_id, seq, text, author)
                   VALUES (?, ?, ?, ?, ?)""",
                (sid, version_id, i, s["text"], s.get("author", author)),
            )
            for src in dict.fromkeys(s["covers"]):
                conn.execute("INSERT INTO alignments (rendered_sentence_id, source_sentence_id) VALUES (?, ?)",
                             (sid, src))
        for t in terms or []:
            conn.execute(
                """INSERT INTO term_occurrences (id, rendering_version_id, entry_id, entry_version_id,
                       rendered_sentence_id, r_start, r_end, source_sentence_id, s_start, s_end)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (new_id(), version_id, t["entry_id"], t["entry_version_id"], sentence_ids[t["sentence_index"]],
                 t["r_start"], t["r_end"], t["source_sentence_id"], t["s_start"], t["s_end"]),
            )
        if annotations:
            quality_repo.insert_annotations(db, version_id, annotations, sentence_ids)
        if notes:
            # A new note names the call that wrote it; one carried from an earlier version already does.
            notes_repo.insert_notes(db, version_id, [{"provenance_call_id": provenance_call_id, **n} for n in notes])
    return {"id": version_id, "seq": seq, "sentence_ids": sentence_ids, "text": text}


def get_version_row(db: Database, version_id: str):
    return db.one("SELECT * FROM rendering_versions WHERE id = ?", (version_id,))


def versions_for_chunk(db: Database, chunk_id: str):
    return db.all("SELECT * FROM rendering_versions WHERE chunk_id = ? ORDER BY seq", (chunk_id,))


def version_count(db: Database, chunk_id: str) -> int:
    return int(db.one("SELECT COUNT(*) AS n FROM rendering_versions WHERE chunk_id = ?", (chunk_id,))["n"])


def version_detail(db: Database, version_id: str) -> dict[str, Any] | None:
    """The ``shown_version`` payload shape of contracts/http-api.md."""
    v = get_version_row(db, version_id)
    if v is None:
        return None
    sentences = db.all("SELECT * FROM rendered_sentences WHERE rendering_version_id = ? ORDER BY seq", (version_id,))
    covers: dict[str, list[str]] = {s["id"]: [] for s in sentences}
    for a in db.all(
        """SELECT a.rendered_sentence_id, a.source_sentence_id FROM alignments a
           JOIN rendered_sentences r ON r.id = a.rendered_sentence_id
           JOIN source_sentences s ON s.id = a.source_sentence_id
           WHERE r.rendering_version_id = ? ORDER BY r.seq, s.seq""", (version_id,)):
        covers[a["rendered_sentence_id"]].append(a["source_sentence_id"])
    terms = db.all(
        """SELECT t.* FROM term_occurrences t JOIN rendered_sentences r ON r.id = t.rendered_sentence_id
           WHERE t.rendering_version_id = ? ORDER BY r.seq, t.r_start""", (version_id,))
    return {
        "id": v["id"],
        "seq": v["seq"],
        "count": version_count(db, v["chunk_id"]),
        "author": v["author"],
        "edited": v["author"] == "user",
        "request": loads(v["request"], {}),
        "created_at": v["created_at"],
        "provenance_call_id": v["provenance_call_id"],
        "preread_version_id": v["preread_version_id"],
        "source_text_sha256": v["source_text_sha256"],
        "based_on_version_id": v["based_on_version_id"],
        "text": v["text"],
        "role_in_paragraph": v["role_in_paragraph"],
        "notes": notes_repo.notes_for_version(db, version_id),
        "sentences": [
            {"id": s["id"], "text": s["text"], "author": s["author"], "covers": covers[s["id"]]}
            for s in sentences
        ],
        "terms": [
            {"entry_id": t["entry_id"], "entry_version_id": t["entry_version_id"],
             "rendered_sentence_id": t["rendered_sentence_id"], "r_start": t["r_start"], "r_end": t["r_end"],
             "source_sentence_id": t["source_sentence_id"], "s_start": t["s_start"], "s_end": t["s_end"]}
            for t in terms
        ],
    }


def used_variants(db: Database, chunk_id: str) -> set[int]:
    out = set()
    for v in versions_for_chunk(db, chunk_id):
        req = loads(v["request"], {})
        if isinstance(req.get("variant"), int):
            out.add(req["variant"])
    return out


# --- background notes -------------------------------------------------------------------------

def insert_background(db: Database, *, chunk_id: str | None, topic: str, text: str,
                      provenance_call_id: str, entry_id: str | None = None) -> str:
    nid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO background_notes (id, chunk_id, entry_id, topic, text, provenance_call_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (nid, chunk_id, entry_id, topic, text, provenance_call_id, now_iso()),
        )
    return nid


def latest_background(db: Database, chunk_id: str):
    return db.one(
        "SELECT * FROM background_notes WHERE chunk_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (chunk_id,),
    )


# --- render jobs ------------------------------------------------------------------------------

def insert_job(db: Database, *, reading_unit_id: str, estimate: dict, confirmed: bool) -> str:
    jid = new_id()
    ts = now_iso()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO render_jobs (id, reading_unit_id, estimate, confirmed_at, status, created_at)
               VALUES (?, ?, ?, ?, 'running', ?)""",
            (jid, reading_unit_id, dumps(estimate), ts if confirmed else None, ts),
        )
    return jid


def set_job_status(db: Database, job_id: str, status: str) -> None:
    with db.tx() as conn:
        conn.execute("UPDATE render_jobs SET status = ? WHERE id = ?", (status, job_id))


def interrupt_running_jobs(db: Database) -> None:
    with db.tx() as conn:
        conn.execute("UPDATE render_jobs SET status = 'interrupted' WHERE status = 'running'")


def get_job(db: Database, job_id: str):
    return db.one("SELECT * FROM render_jobs WHERE id = ?", (job_id,))


# --- self-check -------------------------------------------------------------------------------

def insert_self_check(db: Database, *, chunk_id: str, rendering_version_id: str, before: str,
                      after: str | None) -> str:
    sid = new_id()
    with db.tx() as conn:
        conn.execute(
            """INSERT INTO self_checks (id, chunk_id, rendering_version_id, before, after, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (sid, chunk_id, rendering_version_id, before, after, now_iso()),
        )
    return sid


def self_check_summary(db: Database) -> dict[str, Any]:
    rows = db.all("SELECT before, after FROM self_checks")
    n = len(rows)
    if not n:
        return {"answered": 0, "before_yes_share": None, "after_yes_share": None}
    with_after = [r for r in rows if r["after"] is not None]
    return {
        "answered": n,
        "before_yes_share": sum(r["before"] == "yes" for r in rows) / n,
        "after_yes_share": (sum(r["after"] == "yes" for r in with_after) / len(with_after)) if with_after else None,
    }
