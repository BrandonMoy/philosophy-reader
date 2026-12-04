"""Paths, ports, and bind rules (research R2, R7, R13)."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path

import platformdirs

APP_NAME = "PhilosophyReader"
DEFAULT_PORT = 8765
DEFAULT_HOST = "127.0.0.1"
LONG_PATH_THRESHOLD = 240
_LONG_PREFIX = "\\\\?\\"
_UNC_LONG_PREFIX = "\\\\?\\UNC\\"

REPO_ROOT = Path(__file__).resolve().parents[2]


def default_data_dir() -> Path:
    """``%LOCALAPPDATA%\\PhilosophyReader`` on Windows (never roaming, never in the repo)."""
    return Path(platformdirs.user_data_dir(APP_NAME, appauthor=False, roaming=False))


def default_profiles_dir() -> Path:
    return REPO_ROOT / "profiles"


def long_path(path: Path | str) -> Path:
    """Return a path usable for file I/O even when it is longer than MAX_PATH.

    On Windows, absolute paths over 240 characters get the ``\\\\?\\`` prefix. Elsewhere,
    and for short paths, the path is returned unchanged. Idempotent.
    """
    p = Path(path)
    s = str(p)
    if os.name != "nt" or s.startswith(_LONG_PREFIX) or len(s) <= LONG_PATH_THRESHOLD:
        return p
    s = os.path.abspath(s)
    if s.startswith("\\\\"):  # UNC share
        return Path(_UNC_LONG_PREFIX + s[2:])
    return Path(_LONG_PREFIX + s)


def check_bind_host(host: str) -> None:
    """Refuse anything but the IPv4 loopback address (Principle XIV)."""
    try:
        ok = ipaddress.ip_address(host) == ipaddress.ip_address(DEFAULT_HOST)
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(f"Philosophy Reader only listens on {DEFAULT_HOST}; refusing to bind {host!r}.")


@dataclass(frozen=True)
class Config:
    data_dir: Path = field(default_factory=default_data_dir)
    port: int = DEFAULT_PORT
    host: str = DEFAULT_HOST
    profiles_dir: Path = field(default_factory=default_profiles_dir)
    default_profile: str = "philosophy"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def originals_dir(self) -> Path:
        return self.data_dir / "originals"

    @property
    def pages_dir(self) -> Path:
        return self.data_dir / "pages"

    @property
    def allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    @property
    def allowed_origins(self) -> set[str]:
        return {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.originals_dir, self.pages_dir):
            long_path(d).mkdir(parents=True, exist_ok=True)
