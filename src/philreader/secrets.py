"""API key storage in Windows Credential Manager and log redaction (research R13).

The key is never read from environment variables or files, never sent to the browser, and
never written to logs or recordings.
"""

from __future__ import annotations

import logging
import re

import keyring
from keyring import errors as keyring_errors

SERVICE = "PhilosophyReader"
USER = "anthropic"
SECRET_PATTERN = r"sk-ant-[\w-]+"
_SECRET_RE = re.compile(SECRET_PATTERN)


def redact(text: str) -> str:
    return _SECRET_RE.sub("[redacted]", text)


def contains_secret(text: str) -> bool:
    return bool(_SECRET_RE.search(text))


def get_api_key() -> str | None:
    try:
        return keyring.get_password(SERVICE, USER)
    except keyring_errors.KeyringError:
        return None


def has_api_key() -> bool:
    return bool(get_api_key())


def set_api_key(value: str) -> None:
    keyring.set_password(SERVICE, USER, value.strip())


def delete_api_key() -> None:
    try:
        keyring.delete_password(SERVICE, USER)
    except (KeyError, keyring_errors.PasswordDeleteError, keyring_errors.KeyringError):
        pass


class RedactingFilter(logging.Filter):
    """Replaces anything that looks like an Anthropic key in a log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging crash the app
            return True
        if contains_secret(message):
            record.msg = redact(message)
            record.args = None
        return True


def install_redaction() -> None:
    """Install the filter on the root logger and its handlers (idempotent)."""
    root = logging.getLogger()
    targets = [root, *root.handlers]
    for target in targets:
        if not any(isinstance(f, RedactingFilter) for f in target.filters):
            target.addFilter(RedactingFilter())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "anthropic", "httpx"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, RedactingFilter) for f in lg.filters):
            lg.addFilter(RedactingFilter())
