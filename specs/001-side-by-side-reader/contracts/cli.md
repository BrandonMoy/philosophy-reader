# Contract: Command Line

All commands run natively in PowerShell or cmd on Windows 11 through uv (Principle XIII). There are no
shell scripts and no WSL.

| Command | Network | Purpose |
|---|---|---|
| `uv run philreader` / `uv run philreader serve [--port 8765] [--no-browser]` | Provider only, on demand | Starts the single app process on `127.0.0.1`, generates the session token, and opens `http://127.0.0.1:<port>/#t=<token>` in the default browser. Prints that URL so the reader can reopen it |
| `uv run philreader set-key` | None | Prompts (hidden input) for the Anthropic API key and stores it in Windows Credential Manager |
| `uv run philreader clear-key` | None | Removes the key from Credential Manager |
| `uv run philreader eval [--profile philosophy] [--limit N] [--timing] [--yes]` | **Live, metered** | Renders the evaluation passages, grades them with both judges, grades the seeded-flaw set, applies the judge gates (R15.3), and writes `eval/results/…`. Shows an estimate and asks for confirmation unless `--yes`. `--timing` also records the time to the first streamed row of a chapter render (SC-010). Exit code `4` if the judge gates fail (run is judge-invalid), `5` if the clean share is below 95% |
| `uv run philreader eval --rendering [--case PATH]` | **Live, metered** | Feature 003: see [its plan](../../003-rendering-quality/plan.md) and research R9 |
| `uv run philreader eval seed [--count 50] [--yes]` | **Live, metered** | One-time (or after the passage set changes): generates seeded flaws, checks each one deterministically, and writes the ones that pass to `eval/seeded/` |
| `uv run philreader record <scenario>` | **Live, metered** | Records model responses for test fixtures; scrubs credentials; refuses to write a recording that matches a secret pattern |
| `uv run philreader paths` | None | Prints data directory, database, and originals locations |
| `uv run pytest` | **None** (enforced: a test fixture blocks sockets except loopback) | Default test suite: unit, integration, and UI (Playwright, against loopback) |

Exit codes: `0` success, `1` usage error, `2` missing API key (for live commands), `3` user declined
the cost confirmation.
