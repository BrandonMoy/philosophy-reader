"""Key/value settings (reader preferences, model resolution, calibration)."""

from __future__ import annotations

from typing import Any

from philreader.db.connection import Database, dumps, loads, now_iso


def get(db: Database, key: str, default: Any = None) -> Any:
    row = db.one("SELECT value FROM settings WHERE key = ?", (key,))
    return default if row is None else loads(row["value"])


def set(db: Database, key: str, value: Any) -> None:  # noqa: A001 - mirrors get()
    with db.tx() as conn:
        updated = conn.execute(
            "UPDATE settings SET value = ?, updated_at = ? WHERE key = ?", (dumps(value), now_iso(), key)
        ).rowcount
        if not updated:
            conn.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                         (key, dumps(value), now_iso()))


DEFAULT_OVERLAP_THRESHOLD = 0.70


def overlap_threshold(db: Database) -> float:
    """``checks_overlap_threshold`` (specs/003 data-model "Settings"), one of the reader's settings."""
    return float((get(db, "reader") or {}).get("checks_overlap_threshold", DEFAULT_OVERLAP_THRESHOLD))


def get_all(db: Database) -> dict[str, Any]:
    return {r["key"]: loads(r["value"]) for r in db.all("SELECT key, value FROM settings")}
