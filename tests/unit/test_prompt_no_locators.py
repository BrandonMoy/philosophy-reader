"""Rendering requests never carry page markers or locators (specs/002-source-repair research R5)."""

import re

from philreader.db.repo import chunks as chunks_repo
from philreader.ingest.text_import import import_text
from philreader.render.prompts import UnitContext, build_chunk_request, build_preread_request

MODEL = "claude-opus-5-5"
TEXT = ("A heading\n\nThe first paragraph goes on for a while and contains a sentence. It has another.\n\n"
        "The second paragraph also has text. It ends here.")
FORBIDDEN = re.compile(r"PDF p\.|\[PDF|\bp\. \d+\b|locator|margin_number|→ p\.")


def test_requests_contain_no_locator_strings(db, profile):
    res = import_text(db, profile, title="Demo", text=TEXT)
    uc = UnitContext.load(db, res.reading_unit_ids[0])
    pre = build_preread_request(profile, MODEL, uc, user_entries=[])
    chunks = chunks_repo.chunks_for_unit(db, res.reading_unit_ids[0])
    cr = build_chunk_request(profile, MODEL, uc, [chunks[1]["id"]],
                             {"id": "pre1", "outline": [{"heading": "x", "summary": "y", "blocks": ["p1"]}]}, glossary=[])
    # The owner's instructions quote a page marker as an example of damage; what must stay free of locators is
    # everything built from the document.
    for blob in (pre.system + repr(pre.messages), repr(cr.request.messages)):
        assert not FORBIDDEN.search(blob), FORBIDDEN.search(blob)
