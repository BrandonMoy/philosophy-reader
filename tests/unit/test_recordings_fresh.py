"""Every recording key matches what the current request builders produce."""

from tests.fixtures import rehash


def test_recordings_fresh():
    stale, problems = rehash.run(check=True)
    assert not problems, "\n".join(problems)
    assert not stale, f"stale recordings {stale}: run `uv run python -m tests.fixtures.rehash`"
