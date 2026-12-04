"""Two-judge grading: rubric prompts, verdict merge, judge catch rates, and gates (research R15.2-R15.4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CRITERIA = ["added_claim", "omitted_claim", "strengthened_or_weakened", "dropped_hedge_or_negation",
            "added_example", "term_replaced"]

FLAW_TYPES = ["dropped_hedge", "dropped_negation", "strengthened_modal", "weakened_claim", "omitted_clause",
              "added_claim", "added_example", "term_replaced"]

FLAW_TO_CRITERION = {
    "dropped_hedge": "dropped_hedge_or_negation",
    "dropped_negation": "dropped_hedge_or_negation",
    "strengthened_modal": "strengthened_or_weakened",
    "weakened_claim": "strengthened_or_weakened",
    "omitted_clause": "omitted_claim",
    "added_claim": "added_claim",
    "added_example": "added_example",
    "term_replaced": "term_replaced",
}

VERDICT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["criteria"],
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "pass", "source_span", "rendering_span", "reason"],
                "properties": {
                    "id": {"type": "string", "enum": CRITERIA},
                    "pass": {"type": "boolean"},
                    "source_span": {"type": "string"},
                    "rendering_span": {"type": "string"},
                    "reason": {"type": "string"},
                },
            },
        }
    },
}


# --- verdicts ---------------------------------------------------------------------------------

def failed_criteria(verdict: Any) -> list[str]:
    """Criteria the judge failed; a missing or malformed criterion counts as failed ("malformed")."""
    items = verdict.get("criteria") if isinstance(verdict, dict) else None
    by_id = {c.get("id"): c for c in items or [] if isinstance(c, dict)}
    out = []
    for cid in CRITERIA:
        c = by_id.get(cid)
        if c is None or not isinstance(c.get("pass"), bool):
            out.append(cid)
        elif not c["pass"]:
            out.append(cid)
    return out


def merge_verdicts(v1: Any, v2: Any) -> dict[str, Any]:
    """Clean only if both judges pass every criterion. Any disagreement is not clean and flagged."""
    f1, f2 = failed_criteria(v1), failed_criteria(v2)
    clean = not f1 and not f2
    flagged = set(f1) != set(f2)
    return {"clean": clean, "flagged": flagged, "failed": {"j1": f1, "j2": f2}}


# --- judge quality on seeded flaws ------------------------------------------------------------

def caught(item: dict[str, Any], judge: str) -> bool:
    crit = FLAW_TO_CRITERION[item["type"]]
    return crit in failed_criteria(item["verdicts"].get(judge))


def _rates(items: list[dict[str, Any]], pred) -> dict[str, Any]:
    by_type: dict[str, list[bool]] = {}
    for it in items:
        by_type.setdefault(it["type"], []).append(pred(it))
    flat = [x for xs in by_type.values() for x in xs]
    return {"overall": (sum(flat) / len(flat)) if flat else None,
            "by_type": {t: sum(xs) / len(xs) for t, xs in by_type.items()}, "n": len(flat)}


def catch_rates(items: list[dict[str, Any]], judges: list[str]) -> dict[str, Any]:
    out = {j: _rates(items, lambda it, j=j: caught(it, j)) for j in judges}
    out["pair"] = _rates(items, lambda it: any(caught(it, j) for j in judges))
    return out


def gate_results(rates: dict[str, Any], overall: float = 0.90, per_type: float = 0.80) -> dict[str, Any]:
    failures = []
    for judge, r in rates.items():
        if judge == "pair":
            continue
        if r["overall"] is None or r["overall"] < overall:
            failures.append(f"{judge}: overall catch rate {_pct(r['overall'])} (< {_pct(overall)})")
        for t, rate in r["by_type"].items():
            if rate < per_type:
                failures.append(f"{judge}: catch rate for {t} is {_pct(rate)} (< {_pct(per_type)})")
    return {"passed": not failures, "failures": failures, "thresholds": {"overall": overall, "per_type": per_type}}


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.0f}%"


def check_judge_families(renderer_family: str, judges: list[str]) -> None:
    if len(set(judges)) != len(judges):
        raise ValueError("The two judges must be different model families.")
    if renderer_family in judges:
        raise ValueError(f"A judge family ({renderer_family}) may not be the renderer's family; a model would be "
                         f"grading its own output.")


# --- run outcome ------------------------------------------------------------------------------

def clean_shares(results: list[dict[str, Any]]) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for kind in ("initial", "sentence", "repaired"):
        xs = [r["clean"] for r in results if r["kind"] == kind]
        out[kind] = round(sum(xs) / len(xs), 6) if xs else None
    return out


def run_exit_code(*, judges_valid: bool, shares: dict[str, float | None], threshold: float = 0.95) -> int:
    if not judges_valid:
        return 4
    if any(v is not None and v < threshold for v in shares.values()):
        return 5
    return 0


# --- judge requests ---------------------------------------------------------------------------

def load_rubric(path: Path) -> tuple[str, str]:
    """Returns (version, body) of eval/rubric.md (front matter ``version: x``)."""
    raw = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    version = "0"
    body = raw
    if raw.startswith("---\n"):
        end = raw.index("\n---\n", 4)
        for line in raw[4:end].splitlines():
            if line.startswith("version:"):
                version = line.split(":", 1)[1].strip()
        body = raw[end + 5:]
    return version, body.strip() + "\n"


def judge_user_text(item: dict[str, Any]) -> str:
    """The judge sees the source passage, the rendering, its sentence alignment, and the glossary;
    never another judge's verdict."""
    src = "\n".join(f"[{s['label']}] {s['text']}" for s in item["source"])
    ren = "\n".join(f"[{r['id']}] (covers {', '.join(r['covers_labels'])}) {r['text']}" for r in item["rendering"])
    gl = "\n".join(f"- {g['term']} (must appear as \"{g['rendered_as']}\"): {g['gloss']}"
                   for g in item.get("glossary", [])) or "(none)"
    ctx = item.get("context", "")
    parts = []
    if ctx:
        parts.append(f"<context note=\"surrounding text, for reference only\">\n{ctx}\n</context>")
    parts += [f"<source>\n{src}\n</source>", f"<rendering>\n{ren}\n</rendering>", f"<glossary>\n{gl}\n</glossary>",
              "Grade the rendering against the source on every criterion."]
    return "\n\n".join(parts)


def build_judge_request(*, model: str, family: str, rubric_version: str, rubric_body: str, item: dict[str, Any],
                        profile_id: str, profile_version: str, effort: str = "medium"):
    from philreader.render.client import ModelRequest

    return ModelRequest(
        purpose="eval_judge", model_family=family, model_resolved=model, prompt_id="rubric",
        prompt_version=rubric_version, profile_id=profile_id, profile_version=profile_version,
        params={"effort": effort, "max_tokens": 8000, "fallbacks": "none"}, system=rubric_body,
        messages=[{"role": "user", "content": [{"type": "text", "text": judge_user_text(item)}]}],
        output_schema=VERDICT_SCHEMA,
        input_hashes={"item": json.dumps(item.get("id"))}, meta={"kind": "eval_judge", "label": item.get("id")})
