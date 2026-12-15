"""Page markers and the original page image (US6, FR-024)."""

import pytest

from tests.ui.conftest import wait_until

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("page pdfs"))


def confirmed_unit(live_server, path):
    with live_server.http() as h:
        r = h.post("/api/documents/pdf", files={"file": (path.name, path.read_bytes(), "application/pdf")})
        doc_id = r.json()["document"]["id"]
        prop = h.get(f"/api/documents/{doc_id}/boundaries/proposal").json()
        units = h.put(f"/api/documents/{doc_id}/boundaries", json={"boundaries": [
            {"block_start_id": b["block_start_id"], "title": b["title"], "level": 1}
            for b in prop["boundaries"]]}).json()
    return units["reading_units"][0]["id"]


def open_unit(page, unit_id):
    page.goto(page.url.split("#")[0] + f"#/units/{unit_id}")
    page.wait_for_selector(".reader-grid .cell.source")


def test_printed_page_markers_and_mid_paragraph_break(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["bookmarks"]))
    first = page.locator(".cell.margin .page-marker").first
    assert first.text_content().startswith("p. 1")
    assert page.locator(".cell.source .inline-page").count() == 0
    assert page.locator(".cell.margin .margin-break").count() >= 1
    assert page.locator(".cell.margin .margin-break").first.text_content().startswith("→ p. ")
    assert page.locator(".pdf-fallback-notice").count() == 0


def test_view_original_page_keeps_position(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["bookmarks"]))
    page.keyboard.press("j")
    page.keyboard.press("j")
    page.evaluate("window.scrollTo(0, 200)")
    y = page.evaluate("window.scrollY")
    page.locator(".cell.source").first.hover()
    page.locator(".cell.margin .view-page").first.click()
    page.wait_for_selector("#side-panel:not([hidden]) img.page-image")
    wait_until(page, "document.querySelector('#side-panel img.page-image').src.startsWith('blob:')", 10)
    assert page.evaluate("window.scrollY") == y
    page.keyboard.press("Escape")
    page.keyboard.press("p")
    page.wait_for_selector("#side-panel:not([hidden]) img.page-image")
    assert "PDF page" in page.locator("#side-panel").text_content()


def test_fallback_markers_and_notice(page, live_server, pdfs):
    open_unit(page, confirmed_unit(live_server, pdfs["plain"]))
    assert page.locator(".pdf-fallback-notice").count() == 1
    assert page.locator(".cell.margin .page-marker").first.text_content().startswith("PDF p. 1")
