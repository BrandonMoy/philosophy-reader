"""Per-document glossary with user-wins precedence (FR-018/019, Principle V).

Full precedence-safe merge and user edits are implemented in T069; until then the pre-read's
candidates are kept only in PrereadVersion.glossary_candidates.
"""

from __future__ import annotations

from typing import Any


def user_entries(db, document_id: str) -> list[dict[str, Any]]:
    return []


def merge_candidates(db, document_id: str, candidates: list[Any], call_id: str | None) -> list[str]:
    return []


def relevant_entries(db, document_id: str, texts: list[str]) -> list[dict[str, Any]]:
    return []
