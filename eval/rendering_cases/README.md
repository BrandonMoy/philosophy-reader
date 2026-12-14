# Rendering evaluation cases

YAML files scored by `uv run philreader eval --rendering`
(format: `specs/003-rendering-quality/contracts/eval-case.schema.json`).

**Only public-domain or synthetic cases are committed here.** A case built from a copyrighted translation, such
as the *Being and Time* §12 case, goes in `tests/fixtures/local/eval/`, which `.gitignore` already excludes. The
command loads both folders, and its result files hold ids and numbers only, never passage or rendering text.
