"""Glossary term matching and source-offset resolution (FR-011, FR-016).

Rules 5 and 6 of the validator are implemented in T071; until then term occurrences are
accepted only when they resolve exactly, and nothing is required.
"""

from __future__ import annotations

from typing import Any


def resolve_terms(ctx, glossary: dict[str, dict[str, Any]], raw_terms: list[Any], resolved: list[dict[str, Any]],
                  rid_index: dict[str, int]) -> tuple[list[str], list[dict[str, Any]]]:
    return [], []


def check_required_terms(ctx, glossary: dict[str, dict[str, Any]], resolved: list[dict[str, Any]]) -> list[str]:
    return []
