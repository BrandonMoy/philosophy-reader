"""Live source-repair evaluation (specs/002-source-repair research R10, SC-004, Principle X).

Repairs the seeded-damage cases in ``eval/source_repair`` with the real model through the real pipeline and
scores two numbers: the share of damaged words fixed, and the share of correct words changed. Writes
``eval/results/<date>-source-repair-<profile>-<version>.{json,md}``. The scoring is pure and tested offline.
"""

from __future__ import annotations

import difflib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from philreader.db.connection import now_iso
from philreader.evaluation.runner import EVAL_DIR, EvalContext, _confirm
from philreader.ingest.text_import import import_text

TARGET_FIX = 0.98
TARGET_FALSE = 0.005
IGNORED_KINDS = ("marker",)          # a stray footnote digit: the prompt says leave note numbers alone


def _core(word: str) -> str:
    """A token without the punctuation around it: answer keys name "anew1", the text holds "anew1,"."""
    return word.strip(".,;:!?()\"'“”‘’")


def _r_range(ops: list[tuple], i1: int, i2: int, n_r: int) -> tuple[int, int]:
    start = n_r
    for tag, a1, a2, b1, b2 in ops:
        if a1 <= i1 < a2:
            start = b1 + (i1 - a1) if tag == "equal" else b1
            break
    end = 0
    for tag, a1, a2, b1, b2 in ops:
        if a1 < i2 <= a2:
            end = b1 + (i2 - a1) if tag == "equal" else b2
            break
    return start, max(start, end)


def score_case(original: str, damaged: str, repaired: str, items: list[dict[str, Any]] | None = None,
               protected: list[str] | None = None) -> dict[str, Any]:
    """Word-level scores for one case."""
    D, O, R = damaged.split(), original.split(), repaired.split()
    ignored = {_core(w) for it in (items or []) if it.get("kind") in IGNORED_KINDS for w in it["damaged"].split()}
    kinds: dict[str, str] = {}
    for it in items or []:
        for w in it["damaged"].split():
            kinds.setdefault(_core(w), it["kind"])
    do = difflib.SequenceMatcher(None, D, O, autojunk=False).get_opcodes()
    dr = difflib.SequenceMatcher(None, D, R, autojunk=False).get_opcodes()
    errors = fixed = correct_words = changed = 0
    by_kind: dict[str, dict[str, int]] = {}
    for tag, i1, i2, j1, j2 in do:
        if tag == "equal":
            for i in range(i1, i2):
                if _core(D[i]) in ignored:
                    continue
                correct_words += 1
                rs, re_ = _r_range(dr, i, i + 1, len(R))
                if R[rs:re_] != [D[i]]:
                    changed += 1
            continue
        if all(_core(w) in ignored for w in D[i1:i2]):
            continue
        errors += 1
        kind = next((kinds[_core(w)] for w in D[i1:i2] if _core(w) in kinds), "other")
        slot = by_kind.setdefault(kind, {"errors": 0, "fixed": 0})
        slot["errors"] += 1
        rs, re_ = _r_range(dr, i1, i2, len(R))
        if R[rs:re_] == O[j1:j2]:
            fixed += 1
            slot["fixed"] += 1
    protected_changed = [p for p in (protected or []) if p in original and p not in repaired]
    return {"errors": errors, "fixed": fixed, "correct_words": correct_words, "changed_correct": changed,
            "fix_rate": fixed / errors if errors else 1.0,
            "false_change_rate": changed / correct_words if correct_words else 0.0,
            "protected_changed": protected_changed, "by_kind": by_kind}


def summarize(scores: list[dict[str, Any]]) -> dict[str, Any]:
    errors = sum(s["errors"] for s in scores)
    fixed = sum(s["fixed"] for s in scores)
    correct = sum(s["correct_words"] for s in scores)
    changed = sum(s["changed_correct"] for s in scores)
    by_kind: dict[str, dict[str, int]] = {}
    for s in scores:
        for k, v in s["by_kind"].items():
            slot = by_kind.setdefault(k, {"errors": 0, "fixed": 0})
            slot["errors"] += v["errors"]
            slot["fixed"] += v["fixed"]
    out = {"errors": errors, "fixed": fixed, "fix_rate": fixed / errors if errors else 1.0,
           "correct_words": correct, "changed_correct": changed,
           "false_change_rate": changed / correct if correct else 0.0,
           "protected_changed": [p for s in scores for p in s["protected_changed"]], "by_kind": by_kind}
    out["passed"] = out["fix_rate"] >= TARGET_FIX and out["false_change_rate"] < TARGET_FALSE and not out["protected_changed"]
    return out


def load_cases(eval_dir: Path = EVAL_DIR, limit: int | None = None) -> list[dict[str, Any]]:
    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((eval_dir / "source_repair").glob("*.json"))]
    return cases[:limit] if limit else cases


async def run_source_repair_eval(ctx: EvalContext, *, limit: int | None, yes: bool,
                                 ask: Callable[[str], str] = input) -> int:
    from philreader.repair import cost as repair_cost
    from philreader.repair.effective import effective_block
    from philreader.repair.run import run_repair

    state = ctx.state
    profile = state.profile()
    resolver = repair_cost.repair_resolver(state)
    if not state.profile().data.get("repair", {}).get("pin") and await resolver.resolve() is None:
        ctx.log("Could not resolve the repair model; check the network and API key.")
        return 1
    cases = load_cases(ctx.eval_dir, limit)
    if not cases:
        ctx.log("No cases found; run `uv run python eval/tools/build_source_repair.py` first.")
        return 1
    docs = []
    for case in cases:
        res = import_text(state.db, profile, title=case["id"], text=case["damaged"])
        docs.append((case, res.document_id))
    estimates = [repair_cost.repair_estimate(state, doc_id, None, force=True) for _, doc_id in docs]
    low = sum(e["est_usd_low"] for e in estimates)
    high = sum(e["est_usd_high"] for e in estimates)
    model = estimates[0]["model"]
    ctx.log(f"Source repair evaluation of profile {profile.id} {profile.version}: {len(cases)} cases, model {model}.")
    ctx.log(f"Estimated cost: ${low:.2f} - ${high:.2f} (cached groups are free).")
    if not _confirm("Proceed? [y/N] ", yes, ask):
        return 3
    scores, rows = [], []
    for (case, doc_id), est in zip(docs, estimates):
        run = await run_repair(state, doc_id, est["pages"], est, lambda ev: None, force=True)
        failed = [g["reason"] for g in run["groups"] if g["status"] == "failed"]
        if failed:  # a case the model never repaired is not a score; write nothing
            ctx.log(f"{case['id']}: the repair call failed, so nothing was scored. {failed[0]}")
            return 1
        blocks = state.db.all("""SELECT b.id FROM blocks b JOIN reading_units u ON u.id = b.reading_unit_id
                                 WHERE u.document_id = ? ORDER BY u.seq, b.seq""", (doc_id,))
        repaired = "\n\n".join(effective_block(state.db, b["id"]).text for b in blocks)
        s = score_case(case["original"], case["damaged"], repaired, case["items"], case["protected"])
        scores.append(s)
        rows.append({"id": case["id"], **s})
        ctx.log(f"{case['id']}: fixed {s['fixed']}/{s['errors']}, correct words changed {s['changed_correct']}/{s['correct_words']}")
    summary = summarize(scores)
    repair_prompt = profile.prompt("repair").version
    out = {"kind": "source_repair", "profile": profile.id, "profile_version": profile.version,
           "repair_prompt_version": repair_prompt, "model": model, "started_at": ctx.started_at or now_iso(),
           "summary": summary, "cases": rows,
           "targets": {"fix_rate": TARGET_FIX, "false_change_rate": TARGET_FALSE}}
    results = ctx.eval_dir / "results"
    results.mkdir(parents=True, exist_ok=True)
    stem = f"{datetime.now(UTC):%Y-%m-%d}-source-repair-{profile.id}-{profile.version}"
    (results / f"{stem}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (results / f"{stem}.md").write_text(_markdown(out), encoding="utf-8")
    ctx.log(f"Fixed {summary['fix_rate']:.1%} of damaged words (target >= {TARGET_FIX:.0%}); changed "
            f"{summary['false_change_rate']:.2%} of correct words (target < {TARGET_FALSE:.1%}). "
            f"{'PASSED' if summary['passed'] else 'NOT PASSED'}. Results: {results / stem}.json")
    return 0 if summary["passed"] else 1


def _markdown(out: dict[str, Any]) -> str:
    s = out["summary"]
    lines = [f"# Source repair evaluation: {out['profile']} {out['profile_version']}",
             f"Repair prompt {out['repair_prompt_version']}, model {out['model']}.", "",
             f"- Damaged words fixed: {s['fixed']}/{s['errors']} ({s['fix_rate']:.1%}), target >= {TARGET_FIX:.0%}",
             f"- Correct words changed: {s['changed_correct']}/{s['correct_words']} ({s['false_change_rate']:.2%}), target < {TARGET_FALSE:.1%}",
             f"- Protected strings changed: {len(s['protected_changed'])}",
             f"- Result: {'passed' if s['passed'] else 'not passed'}", "", "| damage type | errors | fixed |", "|---|---|---|"]
    for kind, v in sorted(s["by_kind"].items()):
        lines.append(f"| {kind} | {v['errors']} | {v['fixed']} |")
    return "\n".join(lines) + "\n"
