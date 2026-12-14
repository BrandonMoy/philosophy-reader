"""SQLite connection, migrations, and shared conventions (data-model.md § Conventions)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from philreader.config import long_path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ulid_lock = threading.Lock()
_last_ulid = [0, 0]  # [ms, random]


def new_id() -> str:
    """A ULID (26 chars, Crockford base32), monotonic within the process."""
    with _ulid_lock:
        ms = int(time.time() * 1000)
        if ms <= _last_ulid[0]:
            ms = _last_ulid[0]
            rand = _last_ulid[1] + 1
        else:
            rand = int.from_bytes(os.urandom(10), "big") >> 1  # leave headroom for increments
        _last_ulid[0], _last_ulid[1] = ms, rand
    value = (ms << 80) | (rand & ((1 << 80) - 1))
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_iso(value: str) -> datetime:
    return datetime.strptime(value.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S.%f%z") if "." in value \
        else datetime.strptime(value.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def sha256_nfc(text: str) -> str:
    return hashlib.sha256(nfc(text).encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: str | None, default: Any = None) -> Any:
    if value is None:
        return default
    return json.loads(value)


def _migration_files() -> list[tuple[int, Path]]:
    out = []
    for p in sorted(MIGRATIONS_DIR.glob("*.sql")):
        m = re.match(r"(\d+)_", p.name)
        if m:
            out.append((int(m.group(1)), p))
    return out


def migrate(conn: sqlite3.Connection) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, path in _migration_files():
        if number <= current:
            continue
        sql = path.read_text(encoding="utf-8")
        # A migration that swaps a table other tables point at (SQLite cannot alter a CHECK) starts with
        # "-- migrate: foreign_keys=off". The pragma is a no-op inside a transaction, so it is set here, and the
        # result is verified before enforcement is switched back on (SQLite's documented procedure).
        fk_off = sql.lstrip().startswith("-- migrate: foreign_keys=off")
        if fk_off:
            conn.execute("PRAGMA foreign_keys = OFF")
        try:
            conn.executescript("BEGIN;\n" + sql + f"\nPRAGMA user_version = {number};\nCOMMIT;")
            if fk_off:
                broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise sqlite3.IntegrityError(f"migration {number} left {len(broken)} broken foreign keys")
        finally:
            if fk_off:
                conn.execute("PRAGMA foreign_keys = ON")


def connect(path: Path | str) -> sqlite3.Connection:
    target = str(path)
    if target != ":memory:":
        long_path(Path(target).parent).mkdir(parents=True, exist_ok=True)
        target = str(long_path(Path(target)))
    conn = sqlite3.connect(target, check_same_thread=False, isolation_level=None, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


class Database:
    """One shared connection guarded by a re-entrant lock.

    The app is single-user and every statement is short, so one connection serialised by a
    lock keeps transactions simple across the event loop and FastAPI's thread pool.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.lock = threading.RLock()
        self._depth = 0

    @classmethod
    def open(cls, path: Path | str) -> "Database":
        conn = connect(path)
        migrate(conn)
        return cls(conn)

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A transaction (nested calls join the outer one)."""
        with self.lock:
            outer = self._depth == 0
            if outer:
                self.conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield self.conn
            except BaseException:
                self._depth -= 1
                if outer:
                    self.conn.execute("ROLLBACK")
                raise
            else:
                self._depth -= 1
                if outer:
                    self.conn.execute("COMMIT")

    def execute(self, sql: str, params: Any = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, params)

    def one(self, sql: str, params: Any = ()) -> sqlite3.Row | None:
        with self.lock:
            return self.conn.execute(sql, params).fetchone()

    def all(self, sql: str, params: Any = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, params).fetchall()
