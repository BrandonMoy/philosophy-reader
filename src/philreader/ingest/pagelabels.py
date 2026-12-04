"""Printed page numbers (research R3b).

v1 of this module (US3) uses PDF page labels when defined and otherwise falls back to the file
index; inference from removed running elements is added in US6 (T117).
"""

from __future__ import annotations

from typing import Any


def assign_labels(pages: list[dict[str, Any]], removed: list[dict[str, Any]]) -> tuple[str, list[str | None], list[str]]:
    labels = [p.get("label") for p in pages]
    if any(labels):
        return "labels", labels, []
    return "file_index", [None] * len(pages), ["page_numbering_fallback"]
