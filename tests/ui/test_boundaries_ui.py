"""Boundary confirmation on thumbnails (US3, FR-003)."""

import pytest

from tests.ui.conftest import wait_until

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    from tests.fixtures.make_pdfs import make_all

    return make_all(tmp_path_factory.mktemp("ui pdfs"))


def import_via_ui(page, path):
    page.goto(page.url.split("#")[0] + "#/import")
    page.wait_for_selector("#pdf-file")
    page.set_input_files("#pdf-file", str(path))
    page.click("#pdf-form button[type=submit]")
    page.wait_for_selector(".boundary-list li")


def test_bookmarks_move_add_remove_confirm(page, pdfs):
    import_via_ui(page, pdfs["bookmarks"])
    assert page.locator(".thumb img").count() >= 10
    wait_until(page, "[...document.querySelectorAll('.thumb img')].every(i => i.src.startsWith('blob:'))", 15)
    assert page.locator(".boundary-marker").count() == 3
    assert page.locator(".inferred-notice").count() == 0
    rows = page.locator(".boundary-list li")
    assert rows.count() == 3
    # Remove the third, retitle the first, move the second to a block on page 6, add one on page 5.
    rows.nth(2).locator("button.remove").click()
    rows.nth(0).locator("input.title").fill("Kant")
    rows.nth(1).locator("input.page").fill("7")
    rows.nth(1).locator("input.page").dispatch_event("change")
    wait_until(page, "document.querySelectorAll('.boundary-list li')[1].querySelector('select.block option')")
    page.locator(".thumb[data-page='4'] button.add-here").click()
    wait_until(page, "document.querySelectorAll('.boundary-list li').length === 3")
    page.click("#confirm-boundaries")
    page.wait_for_selector(".doc-list, .reader-grid")
    page.goto(page.url.split("#")[0] + "#/library")
    page.wait_for_selector(".doc-list")
    entry = page.locator(".doc-list > li").filter(has=page.locator("strong", has_text="with bookmarks"))
    titles = entry.locator(".units a").all_text_contents()
    assert titles[0] == "Kant" and len(titles) == 3


def test_headings_proposal_shows_inferred_notice(page, pdfs):
    import_via_ui(page, pdfs["headings"])
    assert page.locator(".inferred-notice").count() == 1
    assert page.locator(".boundary-list li").count() == 3
