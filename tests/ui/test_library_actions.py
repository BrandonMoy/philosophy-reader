"""Library actions: delete a document and re-extract a PDF."""

import pytest

from tests.ui.conftest import seed_text_document, wait_until

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("ui library pdfs"))


def open_library(page):
    # The page starts on #/library; go elsewhere first so the hash change re-renders the list.
    page.goto(page.url.split("#")[0] + "#/import")
    page.wait_for_selector("#pdf-file")
    page.goto(page.url.split("#")[0] + "#/library")
    page.wait_for_selector(".doc-list")


def entry(page, title):
    return page.locator(".doc-list > li").filter(has=page.locator("strong", has_text=title))


def test_delete_asks_then_deletes_document(page, live_server):
    title = "Library deletion test document"
    seed_text_document(live_server, title, "A first paragraph to remove.\n\nAnd a second one.")
    open_library(page)
    assert entry(page, title).count() == 1
    entry(page, title).locator("button.delete-doc").click()
    page.wait_for_selector("#library-dialog")
    page.locator("#library-dialog button", has_text="Cancel").click()
    assert page.locator("#library-dialog").count() == 0
    assert entry(page, title).count() == 1
    entry(page, title).locator("button.delete-doc").click()
    page.locator("#library-dialog button", has_text="Delete permanently").click()
    wait_until(page, f"![...document.querySelectorAll('.doc-list strong')].some(s => s.textContent === {title!r})")
    assert page.errors == []


def test_reextract_button_only_on_pdfs(page, live_server, pdfs):
    with live_server.http() as h:
        r = h.post("/api/documents/pdf", files={"file": (pdfs["bookmarks"].name, pdfs["bookmarks"].read_bytes(),
                                                          "application/pdf")})
        assert r.status_code in (200, 201), r.text
        doc_id = r.json()["document"]["id"]
    seed_text_document(live_server, "Pasted text without re-extract", "Only one paragraph.")
    open_library(page)
    assert entry(page, "Pasted text without re-extract").locator("button.reextract").count() == 0
    pdf = page.locator(f".doc-list > li:has(button.reextract[data-doc=\"{doc_id}\"])")
    pdf.locator("button.reextract").click()
    page.locator("#library-dialog button", has_text="Re-extract").click()
    # The extractor is unchanged, so nothing is written and the library says so.
    wait_until(page, "document.getElementById('toast').textContent.includes('same text')")
    assert page.errors == []
