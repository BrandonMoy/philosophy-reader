"""`philreader eval` and `philreader eval seed` (live, metered; contracts/cli.md)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from philreader import secrets as prsecrets
from philreader.evaluation import judges as J
from philreader.evaluation.runner import EVAL_DIR, EvalContext, load_config, make_state, run_eval, run_seed
from philreader.render.client import AnthropicClient, ModelError

EXIT_NO_KEY = 2


def run(args) -> int:
    if not prsecrets.has_api_key():
        print("No API key is stored. Run `uv run philreader set-key` first.", file=sys.stderr)
        return EXIT_NO_KEY
    prsecrets.install_redaction()
    config = load_config(EVAL_DIR)
    state = make_state(AnthropicClient(), args.profile)
    version, body = J.load_rubric(EVAL_DIR / "rubric.md")
    ctx = EvalContext(state=state, config=config, eval_dir=EVAL_DIR, judges=list(config["judges"]),
                      rubric_version=version, rubric_body=body)
    try:
        if getattr(args, "source_repair", False):
            from philreader.evaluation.source_repair_eval import run_source_repair_eval

            return asyncio.run(run_source_repair_eval(ctx, limit=args.limit, yes=args.yes))
        if getattr(args, "rendering", False):
            from philreader.evaluation.rendering_eval import run_rendering_eval

            case = Path(args.case) if args.case else None
            return asyncio.run(run_rendering_eval(ctx, case_path=case, yes=args.yes))
        if args.action == "seed":
            return asyncio.run(run_seed(ctx, count=args.count, yes=args.yes))
        return asyncio.run(run_eval(ctx, limit=args.limit, timing=args.timing, yes=args.yes))
    except ValueError as exc:  # e.g. judge family equals renderer family
        print(str(exc), file=sys.stderr)
        return 1
    except ModelError as err:
        print(err.message, file=sys.stderr)
        return EXIT_NO_KEY if err.kind in ("auth", "no_key") else 1
    finally:
        state.db.close()
