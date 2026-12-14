"""Live evaluation (research R15.4): render the passages with the two-pass pipeline, grade with two
judges from other model families, grade the seeded-flaw set, apply the judge gates, and write
``eval/results/<date>-<profile>-<version>.{json,md}``.

Everything goes through the content-addressed cache, so repeated runs pay only for what changed.
The evaluation keeps its own database (``<data dir>/eval/app.db``), separate from the reader's.
"""

from __future__ import annotations

import asyncio
import json
import time
import tomllib
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from philreader.config import REPO_ROOT, Config, default_data_dir
from philreader.db.connection import Database, now_iso
from philreader.db.repo import calls as calls_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.evaluation import judges as J
from philreader.evaluation.seed import EDIT_SCHEMA, apply_edit, build_seed_request, check_edit, load_seeded, write_seeded
from philreader.evaluation.signals import compute_signals, flag_passage
from philreader.glossary.protected import find_forms
from philreader.render.alignment import validate_batch
from philreader.render.cache import InvalidOutput, execute
from philreader.render.client import ModelClient, ModelError
from philreader.render.cost import THINKING_ALLOWANCE, price_for, unit_estimate
from philreader.render.models import ModelResolver
from philreader.render.profiles import ModelSettings, load_pricing
from philreader.render.prompts import UnitContext, build_chunk_request

EVAL_DIR = REPO_ROOT / "eval"


@dataclass
class EvalContext:
    state: Any                     # AppState for the evaluation database
    config: dict[str, Any]
    eval_dir: Path
    judges: list[str]
    judge_models: dict[str, str] = field(default_factory=dict)
    rubric_version: str = ""
    rubric_body: str = ""
    started_at: str = ""
    log: Callable[[str], None] = print


def load_config(eval_dir: Path = EVAL_DIR) -> dict[str, Any]:
    return tomllib.loads((eval_dir / "config.toml").read_text(encoding="utf-8"))


def load_passages(eval_dir: Path, limit: int | None = None) -> list[dict[str, Any]]:
    paths = sorted((eval_dir / "passages").glob("*.json"))
    items = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    return items[:limit] if limit else items


def make_state(client: ModelClient, profile_id: str, data_dir: Path | None = None):
    from philreader.server.app import AppState

    config = Config(data_dir=(data_dir or default_data_dir()) / "eval", default_profile=profile_id)
    config.ensure_dirs()
    db = Database.open(config.db_path)
    return AppState(config=config, db=db, client=client, token="eval", pricing=load_pricing(config.profiles_dir))


async def resolve_all(ctx: EvalContext) -> None:
    renderer = await ctx.state.resolver().resolve()
    if renderer is None:
        raise ModelError("offline", "Could not resolve the renderer model; check the network and API key.")
    for fam in ctx.judges:
        model = await ModelResolver(ctx.state.db, ctx.state.client, ModelSettings(family=fam),
                                    key=f"resolved_model:{fam}").resolve()
        if model is None:
            raise ModelError("offline", f"Could not resolve a {fam} model for judging.")
        ctx.judge_models[fam] = model


# --- passages -> renderings ---------------------------------------------------------------------

def passage_text(p: dict[str, Any]) -> str:
    return "\n\n".join(p["paragraphs"])


def import_passage(ctx: EvalContext, p: dict[str, Any]) -> str:
    from philreader.ingest.text_import import import_text

    res = import_text(ctx.state.db, ctx.state.profile(), title=f"{p['work']} [{p['id']}]", text=passage_text(p))
    return res.reading_unit_ids[0]


def target_chunk_ids(uc: UnitContext, p: dict[str, Any]) -> list[str]:
    block = uc.blocks[p["target"]]
    return [c["id"] for c in uc.block_chunks(block["id"])]


async def ensure_preread(ctx: EvalContext, unit_id: str) -> dict[str, Any]:
    from philreader.render.preread import run_preread

    pre = renderings_repo.latest_preread(ctx.state.db, unit_id, status="ready")
    if pre is None:
        pre = await run_preread(ctx.state, unit_id, emit=lambda ev: None)
    return pre


async def render_passage(ctx: EvalContext, p: dict[str, Any], timing: dict | None = None) -> dict[str, Any]:
    from philreader.render.chunk_render import render_batch

    unit_id = import_passage(ctx, p)
    t0 = time.monotonic()
    first = {}

    pre = await ensure_preread(ctx, unit_id)
    uc = UnitContext.load(ctx.state.db, unit_id)
    targets = target_chunk_ids(uc, p)
    pending = [c for c in targets if uc.chunk(c)["status"] != "ready"]
    for batch in uc.plan_batches(ctx.state.profile(), pending):
        await render_batch(ctx.state, uc, batch, pre, emit=lambda ev: None, purpose="eval_render",
                           on_first_token=lambda: first.setdefault("t", time.monotonic()))
    if timing is not None and "t" in first:
        timing.setdefault("first_row_seconds", []).append(round(first["t"] - t0, 2))
    return {"passage": p, "unit_id": unit_id, "chunk_ids": targets,
            "initial_versions": {c: initial_version(ctx.state.db, c) for c in targets}}  # as shown, not as first tried


def initial_version(db, chunk_id: str) -> str | None:
    """What the reader was shown for a chunk's initial rendering (what 'initial' grades), independent of later
    regenerations: the quality retry of the first attempt when there is one, since the attempt it replaced was
    rejected (specs/003 research R9)."""
    from philreader.db.connection import loads

    versions = renderings_repo.versions_for_chunk(db, chunk_id)
    for v in versions:
        if v["author"] == "ai" and loads(v["request"], {}).get("kind") == "initial":
            retry = next((r["id"] for r in versions if r["based_on_version_id"] == v["id"]
                          and loads(r["request"], {}).get("kind") == "quality_retry"), None)
            return retry or v["id"]
    return None


def grading_item(ctx: EvalContext, item_id: str, unit_id: str, chunk_ids: list[str],
                 versions: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Collect source, rendering (with alignment), and supplied glossary for the judges."""
    from philreader.glossary import service as glossary

    db = ctx.state.db
    uc = UnitContext.load(db, unit_id)
    source, rendering, glossary_used = [], [], {}
    for cid in chunk_ids:
        chunk = uc.chunk(cid)
        vid = (versions or {}).get(cid) or chunk["shown_version_id"]
        if vid is None:
            return None
        v = renderings_repo.version_detail(db, vid)
        sents = uc.chunk_sentences(cid)
        labels = {s["id"]: s["label"] for s in sents}
        block = uc.block(chunk["block_id"])
        for s in sents:                                      # the graders see what the renderer saw
            source.append({"id": s["id"], "label": s["label"], "text": uc.sentence_text(block, s)})
        for s in v["sentences"]:
            rendering.append({"id": f"{uc.chunk_label(cid)}.{len(rendering) + 1}", "text": s["text"],
                              "covers": s["covers"], "covers_labels": [labels[c] for c in s["covers"]]})
        for t in v["terms"]:
            glossary_used[t["entry_version_id"]] = True
    entries = [e for e in glossary.relevant_entries(db, uc.unit["document_id"], [s["text"] for s in source])]
    ctx_text = "\n\n".join(uc.block_text(b) for b in uc.blocks if b["id"] not in {uc.chunk(c)["block_id"] for c in chunk_ids})
    return {"id": item_id, "source": source, "rendering": rendering, "context": ctx_text[:6000],
            "glossary": [{"term": e["term"], "rendered_as": e["rendered_as"], "gloss": e["gloss"],
                          "surface_forms": e["surface_forms"]} for e in entries]}


async def judge(ctx: EvalContext, item: dict[str, Any]) -> dict[str, Any]:
    profile = ctx.state.profile()
    verdicts = {}
    for fam in ctx.judges:
        req = J.build_judge_request(model=ctx.judge_models[fam], family=fam, rubric_version=ctx.rubric_version,
                                    rubric_body=ctx.rubric_body, item=item, profile_id=profile.id,
                                    profile_version=profile.version,
                                    effort=ctx.config.get("judge_effort", "medium"))
        try:
            out = await execute(ctx.state.db, ctx.state.client, req, pricing=ctx.state.pricing)
            verdicts[fam] = out.data
        except (ModelError, InvalidOutput) as err:
            verdicts[fam] = {"criteria": [], "error": str(err)}
    return verdicts


def summarize_item(ctx: EvalContext, item: dict[str, Any], verdicts: dict[str, Any], kind: str,
                   alignment_valid: bool = True) -> dict[str, Any]:
    profile = ctx.state.profile()
    j1, j2 = ctx.judges
    merged = J.merge_verdicts(verdicts.get(j1), verdicts.get(j2))
    signals = compute_signals(
        [{"id": s["id"], "text": s["text"]} for s in item["source"]],
        [{"text": r["text"], "covers": r["covers"]} for r in item["rendering"]],
        item["glossary"], profile.hedge_cues, profile.negation_cues, alignment_valid=alignment_valid)
    flags = flag_passage(signals, judges_clean=merged["clean"])
    if merged["flagged"]:
        flags = ["judges_disagree", *flags]
    return {"id": item["id"], "kind": kind, "clean": merged["clean"], "flagged": bool(flags), "flags": flags,
            "failed": {j1: merged["failed"]["j1"], j2: merged["failed"]["j2"]}, "signals": signals,
            "verdicts": verdicts, "item": item}


# --- sentence regeneration and repair -------------------------------------------------------------

async def sentence_regeneration(ctx: EvalContext, rendered: dict[str, Any]) -> dict[str, Any] | None:
    from philreader.render.chunk_render import regenerate_sentence

    from philreader.db.repo import chunks as chunks_repo

    db = ctx.state.db
    cid = rendered["chunk_ids"][0]
    base = rendered["initial_versions"].get(cid)
    if base is None:
        return None
    chunks_repo.mark_ready(db, cid, base)  # regenerate from the initial rendering (stable, cacheable)
    v = renderings_repo.version_detail(db, base)
    rid = v["sentences"][0]["id"]
    res = await regenerate_sentence(ctx.state, cid, rid, emit=lambda ev: None, purpose="eval_render")
    if not res.ready:
        return {"id": f"{rendered['passage']['id']}:sentence", "kind": "sentence", "clean": False, "flagged": True,
                "flags": ["sentence_regeneration_failed"], "failed": {}, "signals": {}, "verdicts": {}}
    new_vid = UnitContext.load(db, rendered["unit_id"]).chunk(cid)["shown_version_id"]
    item = grading_item(ctx, f"{rendered['passage']['id']}:sentence", rendered["unit_id"], [cid], {cid: new_vid})
    return summarize_item(ctx, item, await judge(ctx, item), "sentence")


async def repair_item(ctx: EvalContext, rep: dict[str, Any], passages: dict[str, dict]) -> dict[str, Any] | None:
    from philreader.glossary import service as glossary

    p = passages.get(rep["passage"])
    if p is None:
        return None
    db = ctx.state.db
    unit_id = import_passage(ctx, p)
    pre = await ensure_preread(ctx, unit_id)
    uc = UnitContext.load(db, unit_id)
    chunk = uc.chunk_by_label(rep["chunk"])
    profile = ctx.state.profile()
    model = ctx.state.resolver().current()
    entries = glossary.relevant_entries(db, uc.unit["document_id"], [uc.context(chunk["id"]).surrounding_text])
    first = build_chunk_request(profile, model, uc, [chunk["id"]], pre, entries)
    res, batch_errors = validate_batch(first.contexts, first.glossary, rep["output"])
    errors = batch_errors + [e for r in res.values() for e in r.errors]
    if not errors:
        return {"id": rep["id"], "kind": "repaired", "clean": False, "flagged": True,
                "flags": ["repair_fixture_was_valid"], "failed": {}, "signals": {}, "verdicts": {}}
    cr = build_chunk_request(profile, model, uc, [chunk["id"]], pre, entries, repair=(rep["output"], errors))
    cr.request.purpose = "eval_render"

    def validate(data):
        r2, be = validate_batch(cr.contexts, cr.glossary, data)
        return be + [e for r in r2.values() for e in r.errors]

    try:
        out = await execute(db, ctx.state.client, cr.request, pricing=ctx.state.pricing, validate=validate)
    except (ModelError, InvalidOutput) as err:
        return {"id": rep["id"], "kind": "repaired", "clean": False, "flagged": True,
                "flags": [f"repair_failed: {err}"[:200]], "failed": {}, "signals": {}, "verdicts": {}}
    r2, _ = validate_batch(cr.contexts, cr.glossary, out.data)
    result = r2[rep["chunk"]]
    v = renderings_repo.insert_rendering_version(
        db, chunk_id=chunk["id"], author="ai", request={"kind": "eval_repair", "fixture": rep["id"]},
        sentences=result.sentences, preread_version_id=pre["id"], provenance_call_id=out.call_id, terms=result.terms)
    item = grading_item(ctx, f"repair:{rep['id']}", unit_id, [chunk["id"]], {chunk["id"]: v["id"]})
    return summarize_item(ctx, item, await judge(ctx, item), "repaired")


# --- damaged text ---------------------------------------------------------------------------------

def load_damaged(eval_dir: Path) -> list[dict[str, Any]]:
    """Public-domain passages with damage left in the text, each listing its damaged words (specs/002 SC-007)."""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((eval_dir / "damaged").glob("*.json"))]


def changed_words(db, version_id: str, words: list[str]) -> list[int]:
    """Positions of the damaged words the version neither keeps as written nor reports a reading for."""
    from philreader.db.repo import quality_checks as quality_repo

    version = renderings_repo.version_detail(db, version_id)
    rendering = " ".join(s["text"] for s in version["sentences"])
    read = [a["word"] for a in quality_repo.annotations(db, version_id) if a["kind"] == "reading"]
    return [i for i, word in enumerate(words)
            if not find_forms([word], rendering) and not any(word in r or r in word for r in read)]


async def run_damaged(ctx: EvalContext, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Render each case and one regenerated sentence of it; a silently changed damaged word fails."""
    from philreader.ingest.text_import import import_text
    from philreader.render.chunk_render import regenerate_sentence, render_batch

    db = ctx.state.db
    results = []
    for case in cases:
        unit_id = import_text(db, ctx.state.profile(), title=f"damaged {case['id']}",
                              text=case["text"]).reading_unit_ids[0]
        ready: set[str] = set()
        try:
            pre = await ensure_preread(ctx, unit_id)
            uc = UnitContext.load(db, unit_id)
            for batch in uc.plan_batches(ctx.state.profile(), [c["id"] for c in uc.chunks]):
                ready |= set((await render_batch(ctx.state, uc, batch, pre, emit=lambda ev: None,
                                                 purpose="eval_render")).ready)
        except ModelError as err:
            ctx.log(f"{case['id']}: {err.message}")
        uc = UnitContext.load(db, unit_id)
        ids = [c["id"] for c in uc.chunks]
        if len(ready) < len(ids):
            results.append({"id": case["id"], "changed": list(range(len(case["damaged"]))), "rendered": False})
            continue

        def shown() -> str:
            # Damaged words are looked for across the whole passage, so its rows are judged together.
            fresh = UnitContext.load(db, unit_id)
            missing = None
            for cid in ids:
                found = set(changed_words(db, fresh.chunk(cid)["shown_version_id"], case["damaged"]))
                missing = found if missing is None else missing & found
            return sorted(missing or ())

        results.append({"id": case["id"], "changed": shown(), "rendered": True})
        first = renderings_repo.version_detail(db, uc.chunk(ids[0])["shown_version_id"])
        res = await regenerate_sentence(ctx.state, ids[0], first["sentences"][0]["id"], emit=lambda ev: None,
                                        purpose="eval_render")
        results.append({"id": f"{case['id']}:sentence",
                        "changed": shown() if res.ready else list(range(len(case["damaged"]))),
                        "rendered": bool(res.ready)})
    return results


# --- estimate ------------------------------------------------------------------------------------

def estimate_run(ctx: EvalContext, passages: list[dict[str, Any]], seeded: list[dict[str, Any]],
                 n_repair: int, n_sentence: int) -> dict[str, float]:
    render_usd = 0.0
    judge_tokens = 0.0
    for p in passages:
        unit_id = import_passage(ctx, p)
        est = unit_estimate(ctx.state, unit_id)
        # Only the target paragraph's chunks are rendered: scale the chunk part of the estimate.
        uc = UnitContext.load(ctx.state.db, unit_id)
        share = len(target_chunk_ids(uc, p)) / max(1, len(uc.chunks))
        render_usd += est["est_usd_mid"] * max(share, 0.25)
        judge_tokens += len(p["paragraphs"][p["target"]]) / 3.6 * 3 + 1500
    judge_items = len(passages) + n_repair + n_sentence + len(seeded)
    judge_usd = 0.0
    for fam, model in ctx.judge_models.items():
        price = price_for(ctx.state.pricing, model)
        per_item_in = judge_tokens / max(1, len(passages)) + 900
        per_item_out = 700 + THINKING_ALLOWANCE.get(ctx.config.get("judge_effort", "medium"), 1500)
        judge_usd += judge_items * (per_item_in * price["input"] + per_item_out * price["output"]) / 1e6
    mid = render_usd + judge_usd + n_sentence * 0.02 + n_repair * 0.03
    return {"low": round(mid * 0.7, 2), "high": round(mid * 1.3, 2), "mid": mid}


# --- results -------------------------------------------------------------------------------------

def previous_results(results_dir: Path, profile_id: str) -> dict[str, Any] | None:
    files = sorted(p for p in results_dir.glob(f"*-{profile_id}-*.json") if "-source-repair-" not in p.name)
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def write_results(ctx: EvalContext, summary: dict[str, Any]) -> tuple[Path, Path]:
    results_dir = ctx.eval_dir / ctx.config.get("results", {}).get("directory", "results")
    results_dir.mkdir(parents=True, exist_ok=True)
    profile = ctx.state.profile()
    prev = previous_results(results_dir, profile.id)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    base = results_dir / f"{stamp}-{profile.id}-{profile.version}"
    n = 1
    while Path(f"{base}.json").exists():
        n += 1
        base = results_dir / f"{stamp}-{profile.id}-{profile.version}-run{n}"
    summary["previous"] = None if prev is None else {"file": prev.get("file"), "shares": prev.get("shares"),
                                                     "profile_version": prev.get("profile", {}).get("version")}
    summary["file"] = base.name
    json_path, md_path = Path(f"{base}.json"), Path(f"{base}.md")
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md_path.write_text(markdown_report(summary), encoding="utf-8")
    return json_path, md_path


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def markdown_report(s: dict[str, Any]) -> str:
    lines = [f"# Evaluation: {s['profile']['id']} {s['profile']['version']} ({s['date']})", ""]
    lines += [f"- Renderer: `{s['models']['renderer']}` (family {s['models']['renderer_family']})",
              f"- Judges: " + ", ".join(f"`{m}` ({f})" for f, m in s["models"]["judges"].items()),
              f"- Prompts: " + ", ".join(f"{k} {v}" for k, v in s["prompts"].items()),
              f"- Rubric: {s['rubric_version']}",
              f"- Estimated cost of this run: ${s['cost_usd']:.2f}", ""]
    g = s["gates"]
    lines += ["## Judge gates", "", f"**{'PASSED' if g['passed'] else 'FAILED — run is judge-invalid'}** "
              f"(≥ {g['thresholds']['overall'] * 100:.0f}% overall, ≥ {g['thresholds']['per_type'] * 100:.0f}% per flaw type; "
              f"{s['seeded_count']} seeded flaws)", ""]
    for j, r in s["catch_rates"].items():
        types = ", ".join(f"{t} {_pct(v)}" for t, v in sorted(r["by_type"].items()))
        lines.append(f"- {j}: overall {_pct(r['overall'])}; {types}")
    for f in g["failures"]:
        lines.append(f"  - {f}")
    lines += ["", "## Fidelity (clean by both judges)", ""]
    prev = (s.get("previous") or {}).get("shares") or {}
    for kind, share in s["shares"].items():
        cmp = f" (previous: {_pct(prev.get(kind))})" if prev else ""
        lines.append(f"- {kind}: {_pct(share)} of {s['counts'].get(kind, 0)}{cmp}")
    lines += ["", f"Pass criteria: judge gates pass and every clean share ≥ {s['threshold'] * 100:.0f}%. "
              f"Outcome: **{s['outcome']}**", ""]
    if s.get("timing"):
        lines += ["## Timing (SC-010)", "", f"Time to first streamed row: {s['timing']}", ""]
    damaged = s.get("damaged") or {"results": [], "altered": []}
    if damaged["results"]:
        lines += ["## Damaged text", "", f"{len(damaged['altered'])} of {len(damaged['results'])} renderings changed a "
                  "damaged word without recording a reading" + (f": {', '.join(damaged['altered'])}" if damaged["altered"]
                                                              else "") + ".", ""]
    flagged = [r for r in s["results"] if r["flagged"]]
    lines += [f"## Flagged ({len(flagged)})", "", "Optional review. Each shows both judges' failed criteria and the "
              "deterministic signals.", ""]
    for r in flagged:
        lines.append(f"### {r['id']} ({r['kind']})")
        lines.append(f"- flags: {', '.join(r['flags'])}")
        for j, failed in r.get("failed", {}).items():
            lines.append(f"- {j} failed: {', '.join(failed) or 'none'}")
        misses = (r.get("signals") or {}).get("cue_misses") or []
        if misses:
            lines.append("- cue misses: " + ", ".join(f"{m['kind']} '{m['cue']}'" for m in misses))
        for j, v in r.get("verdicts", {}).items():
            for c in (v or {}).get("criteria", []):
                if not c.get("pass"):
                    lines.append(f"  - {j} / {c['id']}: source “{c.get('source_span', '')}” → rendering "
                                 f"“{c.get('rendering_span', '')}”: {c.get('reason', '')}")
        lines.append("")
    lines += ["## Known limits", "",
              "- Seeded flaws only test the failure types that were injected.",
              "- Both judges come from one provider and may share blind spots.",
              "- Nothing measures how often judges wrongly flag good renderings (that only lowers the score).", ""]
    return "\n".join(lines)


# --- entry points ----------------------------------------------------------------------------------

def _confirm(prompt: str, yes: bool, ask: Callable[[str], str]) -> bool:
    if yes:
        return True
    return ask(prompt).strip().lower() in ("y", "yes")


async def run_eval(ctx: EvalContext, *, limit: int | None, timing: bool, yes: bool,
                   ask: Callable[[str], str] = input) -> int:
    from philreader.ingest.text_import import import_text

    profile = ctx.state.profile()
    J.check_judge_families(profile.model.family, ctx.judges)
    ctx.started_at = now_iso()
    await resolve_all(ctx)
    passages = load_passages(ctx.eval_dir, limit)
    seeded = load_seeded(ctx.eval_dir / ctx.config.get("seed", {}).get("directory", "seeded"))
    repairs = [json.loads(p.read_text(encoding="utf-8"))
               for p in sorted((ctx.eval_dir / ctx.config.get("repair", {}).get("directory", "repair")).glob("*.json"))]
    by_id = {p["id"]: p for p in load_passages(ctx.eval_dir)}
    n_sentence = min(int(ctx.config.get("sentence_regeneration", {}).get("sample", 12)), len(passages))
    damaged = load_damaged(ctx.eval_dir)
    if not seeded:
        ctx.log("No seeded flaws found; run `philreader eval seed` first (judge gates cannot be computed).")
    est = estimate_run(ctx, passages, seeded, len(repairs), n_sentence)
    for case in damaged:
        usd = unit_estimate(ctx.state, import_text(ctx.state.db, profile, title=f"damaged {case['id']}",
                                                   text=case["text"]).reading_unit_ids[0])["est_usd_high"]
        est = {**est, "low": round(est["low"] + usd / 2, 2), "high": round(est["high"] + usd * 1.5, 2)}
    ctx.log(f"Evaluation of profile {profile.id} {profile.version}: {len(passages)} passages, {len(seeded)} seeded "
            f"flaws, {len(repairs)} repair fixtures, {n_sentence} sentence regenerations, {len(damaged)} damaged-text "
            f"cases.")
    ctx.log(f"Renderer {ctx.state.resolver().current()}; judges {ctx.judge_models}.")
    ctx.log(f"Estimated cost: ${est['low']:.2f} – ${est['high']:.2f} (cached items are free).")
    if not _confirm("Proceed? [y/N] ", yes, ask):
        return 3

    timing_data: dict[str, Any] = {} if timing else None
    sem = asyncio.Semaphore(4)

    async def one(p):
        async with sem:
            try:
                return await render_passage(ctx, p, timing_data)
            except ModelError as err:
                ctx.log(f"{p['id']}: {err.message}")
                return None

    rendered = [r for r in await asyncio.gather(*(one(p) for p in passages)) if r]
    results: list[dict[str, Any]] = []

    async def grade(r):
        async with sem:
            item = grading_item(ctx, r["passage"]["id"], r["unit_id"], r["chunk_ids"],
                                {c: v for c, v in r["initial_versions"].items() if v})
            if item is None or not all(r["initial_versions"].values()):
                return {"id": r["passage"]["id"], "kind": "initial", "clean": False, "flagged": True,
                        "flags": ["rendering_failed"], "failed": {}, "signals": {}, "verdicts": {}}
            return summarize_item(ctx, item, await judge(ctx, item), "initial")

    results += await asyncio.gather(*(grade(r) for r in rendered))
    for r in rendered[:n_sentence]:
        res = await sentence_regeneration(ctx, r)
        if res:
            results.append(res)
    for rep in repairs:
        res = await repair_item(ctx, rep, by_id)
        if res:
            results.append(res)

    damaged_results = await run_damaged(ctx, damaged)
    altered = [r["id"] for r in damaged_results if r["changed"]]

    seeded_results = []
    for s in seeded:
        verdicts = await judge(ctx, s["item"])
        seeded_results.append({"id": s["id"], "type": s["type"], "verdicts": verdicts})
    rates = J.catch_rates(seeded_results, ctx.judges) if seeded_results else \
        {j: {"overall": None, "by_type": {}, "n": 0} for j in [*ctx.judges, "pair"]}
    gates_cfg = ctx.config.get("gates", {})
    gates = J.gate_results(rates, gates_cfg.get("judge_catch_overall", 0.9), gates_cfg.get("judge_catch_per_type", 0.8))
    shares = J.clean_shares(results)
    threshold = gates_cfg.get("clean_share", 0.95)
    code = J.run_exit_code(judges_valid=gates["passed"], shares=shares, threshold=threshold)
    if code == 0 and altered:
        code = 5
    cost = calls_repo.spent_since(ctx.state.db, ctx.started_at)
    summary = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "profile": {"id": profile.id, "version": profile.version},
        "prompts": {pid: profile.prompt(pid).version for pid in ("preread", "render_philosophy", "render_output", "render_feedback", "render_repair",
                                                                 "render_sentence", "background")
                    if (profile.root / "prompts" / f"{pid}.md").exists()},
        "rubric_version": ctx.rubric_version,
        "models": {"renderer": ctx.state.resolver().current(), "renderer_family": profile.model.family,
                   "judges": ctx.judge_models},
        "shares": shares, "threshold": threshold,
        "counts": {k: sum(1 for r in results if r["kind"] == k) for k in ("initial", "sentence", "repaired")},
        "catch_rates": rates, "gates": gates, "seeded_count": len(seeded_results),
        "outcome": {0: "pass", 4: "judge-invalid", 5: "below threshold"}[code],
        "cost_usd": cost,
        "timing": (timing_data or {}).get("first_row_seconds") if timing else None,
        "results": [{k: v for k, v in r.items() if k != "item"} for r in results],
        "seeded_results": seeded_results,
        "damaged": {"results": damaged_results, "altered": altered},
    }
    json_path, md_path = write_results(ctx, summary)
    ctx.log(f"Wrote {json_path} and {md_path}. Outcome: {summary['outcome']}.")
    return code


async def run_seed(ctx: EvalContext, *, count: int, yes: bool, ask: Callable[[str], str] = input) -> int:
    from philreader.evaluation.judges import FLAW_TYPES

    profile = ctx.state.profile()
    ctx.started_at = now_iso()
    await resolve_all(ctx)
    gen_family = ctx.config.get("seed", {}).get("generator_family", "sonnet")
    gen_model = await ModelResolver(ctx.state.db, ctx.state.client, ModelSettings(family=gen_family),
                                      key=f"resolved_model:{gen_family}").resolve()
    passages = load_passages(ctx.eval_dir)
    step = max(1, len(passages) // max(1, count))
    chosen = passages[::step][:count]
    est = estimate_run(ctx, chosen, [], 0, 0)
    ctx.log(f"Seeding {len(chosen)} flaws (baseline renderings + one edit request each). "
            f"Estimated cost: ${est['low'] * 0.6:.2f} – ${est['high'] * 0.6:.2f}.")
    if not _confirm("Proceed? [y/N] ", yes, ask):
        return 3
    out_dir = ctx.eval_dir / ctx.config.get("seed", {}).get("directory", "seeded")
    written = 0
    for n, p in enumerate(chosen):
        try:
            r = await render_passage(ctx, p)
        except ModelError as err:
            ctx.log(f"{p['id']}: {err.message}")
            continue
        item = grading_item(ctx, p["id"], r["unit_id"], r["chunk_ids"], {c: v for c, v in r["initial_versions"].items() if v})
        if item is None:
            continue
        for attempt in range(3):
            flaw = FLAW_TYPES[(n + attempt) % len(FLAW_TYPES)]
            req = build_seed_request(model=gen_model, family=gen_family, passage_item=item, flaw_type=flaw,
                                     profile_id=profile.id, profile_version=profile.version)
            try:
                out = await execute(ctx.state.db, ctx.state.client, req, pricing=ctx.state.pricing)
            except (ModelError, InvalidOutput) as err:
                ctx.log(f"{p['id']}: seed request failed: {err}")
                continue
            edit = {**out.data, "type": flaw}
            ok, reason = check_edit(item["rendering"], edit, item["glossary"], profile.hedge_cues,
                                    profile.negation_cues)
            if not ok:
                ctx.log(f"{p['id']} {flaw}: edit discarded ({reason})")
                continue
            flawed = {**item, "id": f"seed-{p['id']}-{flaw}", "rendering": apply_edit(item["rendering"], edit)}
            write_seeded(out_dir, {"id": flawed["id"], "passage": p["id"], "type": flaw, "edit": edit,
                                   "item": flawed, "created": now_iso(), "generator": gen_model})
            written += 1
            break
    ctx.log(f"Wrote {written} seeded flaws to {out_dir}.")
    return 0
