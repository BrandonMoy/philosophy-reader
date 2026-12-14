"""Local-only tests: they use the reader's own (copyrighted) scan in tests/fixtures/local/.

Nothing in that folder is committed (.gitignore). The tests are skipped when the folder is missing or empty.
"""

from pathlib import Path

import pytest

LOCAL = Path(__file__).resolve().parents[1] / "fixtures" / "local"


def pytest_collection_modifyitems(config, items):
    have = LOCAL.is_dir() and any(LOCAL.iterdir())
    for item in items:
        if "tests/local" in item.nodeid.replace("\\", "/") or "tests\\local" in item.nodeid:
            item.add_marker(pytest.mark.local)
            if not have:
                item.add_marker(pytest.mark.skip(reason="tests/fixtures/local/ is missing or empty"))
