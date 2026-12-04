"""Page locators for blocks (FR-006, US6-3).

Each block gets a page Locator at offset 0 (its first page) and one at the exact code-point
offset where a paragraph continues onto a new page. The display is the printed page number, or
``[PDF p. N]`` when the document falls back to file indices.
"""

from __future__ import annotations

from typing import Any, Callable

from philreader.db.repo import documents as docs_repo


def display_for(page: dict[str, Any], numbering: str) -> str:
    if numbering != "file_index" and page["printed_label"]:
        return page["printed_label"]
    return f"[PDF p. {page['file_index'] + 1}]"


def locator_builder(db, document_id: str) -> Callable[[dict[str, Any], str], list[dict[str, Any]]] | None:
    doc = docs_repo.get_document(db, document_id)
    if doc is None or doc["kind"] != "pdf":
        return None
    pages = {p["file_index"]: dict(p) for p in docs_repo.pages_for(db, document_id)}
    numbering = doc["page_numbering"]

    def build(xblock: dict[str, Any], text: str) -> list[dict[str, Any]]:
        if xblock.get("page_index") is None:
            return []
        out = []
        first = pages.get(xblock["page_index"])
        if first is not None:
            out.append({"offset": 0, "scheme": "page", "page_id": first["id"], "display": display_for(first, numbering)})
        for brk in xblock.get("page_breaks") or []:
            page = pages.get(brk["page_index"])
            if page is not None and 0 < brk["offset"] < len(text):
                out.append({"offset": brk["offset"], "scheme": "page", "page_id": page["id"],
                            "display": display_for(page, numbering)})
        return out

    return build
