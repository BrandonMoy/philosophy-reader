"""Command line (contracts/cli.md). Exit codes: 0 ok, 1 usage, 2 missing key, 3 declined, 4 judge-invalid,
5 clean share below threshold."""

from __future__ import annotations

import argparse
import getpass
import sys
import webbrowser

from philreader import secrets as prsecrets
from philreader.config import DEFAULT_PORT, Config, check_bind_host, default_data_dir

EXIT_OK, EXIT_USAGE, EXIT_NO_KEY, EXIT_DECLINED, EXIT_JUDGE_INVALID, EXIT_BELOW_THRESHOLD = 0, 1, 2, 3, 4, 5


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="philreader", description="Philosophy Reader: local side-by-side reader.")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("serve", help="start the app on 127.0.0.1 and open the browser (default)")
    s.add_argument("--port", type=int, default=DEFAULT_PORT)
    s.add_argument("--no-browser", action="store_true")

    sub.add_parser("set-key", help="store the Anthropic API key in Windows Credential Manager")
    sub.add_parser("clear-key", help="remove the stored API key")
    sub.add_parser("paths", help="print data locations")

    e = sub.add_parser("eval", help="run the live evaluation set (metered)")
    e.add_argument("action", nargs="?", choices=["seed"], help="'seed' creates the seeded-flaw set")
    e.add_argument("--profile", default="philosophy")
    e.add_argument("--source-repair", action="store_true", help="score the source-repair pass on the seeded-damage cases")
    e.add_argument("--rendering", action="store_true", help="score renderings of the YAML cases (specs/003)")
    e.add_argument("--case", help="with --rendering: one case file or folder instead of the usual folders")
    e.add_argument("--limit", type=int)
    e.add_argument("--count", type=int, default=50)
    e.add_argument("--timing", action="store_true")
    e.add_argument("--yes", action="store_true")

    r = sub.add_parser("record", help="record model responses for a test scenario (metered)")
    r.add_argument("scenario")
    r.add_argument("--yes", action="store_true")
    return p


def cmd_serve(port: int, open_browser: bool) -> int:
    import logging
    import secrets as std_secrets

    import uvicorn

    from philreader.server.app import create_app

    config = Config(port=port)
    check_bind_host(config.host)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    prsecrets.install_redaction()
    token = std_secrets.token_urlsafe(32)
    app = create_app(config, session_token=token)
    url = f"http://127.0.0.1:{port}/#t={token}"
    server = uvicorn.Server(uvicorn.Config(app, host=config.host, port=port, log_level="warning", access_log=False))

    def announce() -> None:
        # Open the browser only once the server is accepting connections (otherwise the first
        # page load can race the startup and show "refused to connect").
        import time

        deadline = time.time() + 60
        while not server.started and not server.should_exit and time.time() < deadline:
            time.sleep(0.05)
        if not server.started:
            return
        print(f"Philosophy Reader is running. Open (or reopen) this link in your browser:\n\n  {url}\n", flush=True)
        if not prsecrets.has_api_key():
            print("No API key is stored yet; rendering needs one. Run `uv run philreader set-key`.\n", flush=True)
        if open_browser:
            webbrowser.open(url)

    import threading

    threading.Thread(target=announce, daemon=True).start()
    try:
        server.run()
    except SystemExit:  # uvicorn exits when the port cannot be bound
        pass
    if not server.started:
        print(f"Could not start the server on 127.0.0.1:{port}. Is another copy already running? "
              f"Try `uv run philreader serve --port {port + 1}`.", file=sys.stderr)
        return EXIT_USAGE
    return EXIT_OK


def cmd_set_key() -> int:
    key = getpass.getpass("Anthropic API key (input hidden): ").strip()
    if not key:
        print("No key entered; nothing stored.", file=sys.stderr)
        return EXIT_USAGE
    prsecrets.set_api_key(key)
    print("Key stored in Windows Credential Manager (service 'PhilosophyReader').")
    return EXIT_OK


def cmd_clear_key() -> int:
    prsecrets.delete_api_key()
    print("Key removed from Credential Manager.")
    return EXIT_OK


def cmd_paths() -> int:
    c = Config(data_dir=default_data_dir())
    print(f"Data directory: {c.data_dir}")
    print(f"Database:       {c.db_path}")
    print(f"Originals:      {c.originals_dir}")
    print(f"Page images:    {c.pages_dir}")
    print(f"Profiles:       {c.profiles_dir}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    command = args.command or "serve"
    if command == "serve":
        return cmd_serve(getattr(args, "port", DEFAULT_PORT), not getattr(args, "no_browser", False))
    if command == "set-key":
        return cmd_set_key()
    if command == "clear-key":
        return cmd_clear_key()
    if command == "paths":
        return cmd_paths()
    if command == "eval":
        from philreader.evaluation import cli as eval_cli

        return eval_cli.run(args)
    if command == "record":
        from philreader.evaluation import record

        return record.run(args)
    return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
