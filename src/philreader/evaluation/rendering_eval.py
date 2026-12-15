"""`philreader eval --rendering`: score renderings of YAML cases (specs/003 research R9, FR-014, FR-015).

Each case is rendered through the live pipeline with its glossary entries added as the reader's own. Terms,
glosses, expected notes (specs/004), forbidden substitutions, overlap, and length ratio are scored deterministically; must-preserve claims
by the two judge families (kept only if both say so). The written results hold ids and numbers only: cases may
quote copyrighted text, which stays in the git-ignored local folder and the local evaluation database.
"""

from __future__ import annotations

import json
import re
import statistics
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

import yaml

from philreader.checks import overlap
from philreader.config import REPO_ROOT
from philreader.db.connection import now_iso
from philreader.db.repo import calls as calls_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.evaluation import judges as J
from philreader.evaluation.runner import EvalContext, _confirm, ensure_preread, resolve_all
from philreader.glossary.protected import find_forms
from philreader.render.cache import InvalidOutput, execute
from philreader.render.client import ModelError, ModelRequest
from philreader.render.cost import THINKING_ALLOWANCE, price_for, unit_estimate
from philreader.render.prompts import UnitContext

SCHEMA_FILE = Path(__file__).parent / "schemas" / "eval-case.schema.json"
LOCAL_DIR = REPO_ROOT / "tests" / "fixtures" / "local" / "eval"
EXIT_BELOW = 5

OVERLAP_MEDIAN_MAX = 0.40     # SC-003
LENGTH_BAND = (1.0, 1.6)      # SC-004
CLAIMS_MIN = 0.90             # SC-005

CLAIMS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["claims"],
    "properties": {"claims": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "kept", "reason"],
        "properties": {"id": {"type": "string"}, "kept": {"type": "boolean"}, "reason": {"type": "string"}}}}},
}

_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool}


# --- cases ---------------------------------------------------------------------------------------

def schema_errors(value: Any, schema: dict[str, Any], where: str = "case") -> list[str]:
    """The part of JSON Schema that the case schema uses."""
    expected = schema.get("type")
    if expected and not isinstance(value, _TYPES[expected]):
        return [f"{where}: expected {expected}"]
    errors: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: must be one of {', '.join(schema['enum'])}")
    if "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append(f"{where}: does not match {schema['pattern']}")
    if expected == "object":
        props = schema.get("properties", {})
        errors += [f"{where}: missing {key}" for key in schema.get("required", []) if key not in value]
        for key, item in value.items():
            if key in props:
                errors += schema_errors(item, props[key], f"{where}.{key}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{where}: unknown field {key}")
    if expected == "array":
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{where}: needs at least {schema['minItems']}")
        for i, item in enumerate(value):
            errors += schema_errors(item, schema.get("items", {}), f"{where}[{i}]")
    return errors


def load_cases(sources: list[Path]) -> list[dict[str, Any]]:
    """Cases from files or folders of ``*.yaml``. A folder that is not there is skipped."""
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    paths: list[Path] = []
    for source in sources:
        paths += sorted(source.glob("*.yaml")) if source.is_dir() else [source] if source.is_file() else []
    cases, seen = [], set()
    for path in paths:
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            raise ValueError(f"{path.name}: cannot be read as YAML ({type(exc).__name__})") from exc
        errors = schema_errors(doc, schema)
        if errors:
            raise ValueError(f"{path.name}: " + "; ".join(errors[:5]))
        if doc["id"] in seen:
            raise ValueError(f"{path.name}: the case id {doc['id']} is used twice")
        seen.add(doc["id"])
        cases.append(doc)
    return cases


# --- scoring (pure) -------------------------------------------------------------------------------

def _count(word: str, text: str) -> int:
    """Whole-word uses of ``word``; a lower-case word also counts where it starts a sentence."""
    forms = {word, word[:1].upper() + word[1:]}
    return len(find_forms(forms, text))


def _has_note(wanted: dict[str, Any], notes: list[dict[str, Any]]) -> bool:
    """A note of an allowed kind whose source words contain the expected ones, or are contained in them."""
    def overlaps(words: str) -> bool:
        return bool(find_forms([wanted["words"]], words, ignore_case=True)
                    or find_forms([words], wanted["words"], ignore_case=True))

    kinds = wanted["kind"].split("|")
    return any(n["kind"] in kinds and overlaps(n["words"]) and (n["disputed"] or not wanted.get("disputed"))
               for n in notes)


def score_paragraph(spec: dict[str, Any], source: str, rendering: str, *, glossed: list[str],
                    entries: list[dict[str, Any]], terms: list[str] | None = None,
                    notes: list[dict[str, Any]] = ()) -> dict[str, Any]:
    """``terms``/glosses/notes are reported by their position in the case's lists, never by their text."""
    wanted = list(spec.get("required_terms", []) if terms is None else terms)
    missing_terms = [i for i, t in enumerate(wanted) if not _count(t, rendering)]
    glosses = spec.get("required_glosses", [])
    missing_glosses = [i for i, w in enumerate(glosses)
                       if not any(find_forms([w], anchor, ignore_case=True) for anchor in glossed)]
    forbidden = [i for i, f in enumerate(spec.get("forbidden_substitutions", []))
                 if _count(f["forbidden"], rendering) > _count(f["forbidden"], source)]
    expected = spec.get("expected_notes", [])
    missing_notes = [i for i, w in enumerate(expected) if not _has_note(w, notes)]
    measured = overlap.measure(rendering, source, source, entries)
    return {"required_terms": {"required": len(wanted), "present": len(wanted) - len(missing_terms),
                               "missing": missing_terms},
            "required_glosses": {"required": len(glosses), "present": len(glosses) - len(missing_glosses),
                                 "missing": missing_glosses},
            "expected_notes": {"required": len(expected), "present": len(expected) - len(missing_notes),
                               "missing": missing_notes},
            "forbidden_found": forbidden,
            "overlap": None if measured["overlap"] is None else round(measured["overlap"], 4),
            "waiver": measured["waiver"], "length_ratio": measured["length_ratio"]}


def merge_claims(first: Any, second: Any, ids: list[str]) -> dict[str, bool]:
    """A claim is kept only if both judges say so; a missing or malformed answer is not."""
    def kept(verdict: Any) -> set[str]:
        items = verdict.get("claims") if isinstance(verdict, dict) else None
        return {c.get("id") for c in items or [] if isinstance(c, dict) and c.get("kept") is True}

    a, b = kept(first), kept(second)
    return {i: i in a and i in b for i in ids}


def totals(paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    rendered = [p for p in paragraphs if p["rendered"]]
    overlaps = [p["overlap"] for p in rendered if p["overlap"] is not None]
    ratios = [p["length_ratio"] for p in rendered if p["length_ratio"] is not None]
    claims = [kept for p in paragraphs for kept in p["claims"].values()]

    def both(key: str) -> dict[str, int]:
        return {"required": sum(p[key]["required"] for p in paragraphs),
                "present": sum(p[key]["present"] for p in paragraphs)}

    return {"paragraphs": len(paragraphs), "rendered": len(rendered),
            "claims": {"required": len(claims), "kept": sum(claims)},
            "required_terms": both("required_terms"), "required_glosses": both("required_glosses"),
            "expected_notes": both("expected_notes"),
            "forbidden_found": sum(len(p["forbidden_found"]) for p in paragraphs),
            "median_overlap": round(statistics.median(overlaps), 4) if overlaps else None,
            "length_ratio": {"min": min(ratios), "max": max(ratios),
                             "in_band": sum(LENGTH_BAND[0] <= r <= LENGTH_BAND[1] for r in ratios),
                             "of": len(ratios)} if ratios else None}


def targets(overall: dict[str, Any]) -> dict[str, bool]:
    claims, ratio = overall["claims"], overall["length_ratio"]
    return {"forbidden": overall["forbidden_found"] == 0,
            "glosses": overall["required_glosses"]["present"] == overall["required_glosses"]["required"],
            "overlap": overall["median_overlap"] is None or overall["median_overlap"] <= OVERLAP_MEDIAN_MAX,
            "length": ratio is None or ratio["in_band"] == ratio["of"],
            "claims": not claims["required"] or claims["kept"] / claims["required"] >= CLAIMS_MIN,
            "terms": overall["required_terms"]["present"] == overall["required_terms"]["required"],
            "notes": overall["expected_notes"]["present"] == overall["expected_notes"]["required"]}


# --- running -------------------------------------------------------------------------------------

def _prepare(ctx: EvalContext, case: dict[str, Any]) -> str:
    """The case as a document, with its glossary entries as the reader's own. Returns the unit id."""
    from philreader.glossary import service as glossary
    from philreader.ingest.text_import import import_text

    db = ctx.state.db
    text = "\n\n".join(re.sub(r"\n\s*\n", "\n", p["text"]).strip() for p in case["paragraphs"])
    res = import_text(db, ctx.state.profile(), title=f"eval case {case['id']}", text=text)
    unit_id = res.reading_unit_ids[0]
    have = {e["key"]: e for e in glossary.current_entries(db, res.document_id)}
    for entry in case.get("glossary", []):
        values = {k: entry[k] for k in ("term", "gloss", "kind", "surface_forms", "confusable_with") if k in entry}
        current = have.get(glossary.normalize_key(entry["term"]))
        if current is None:
            glossary.create_entry(db, res.document_id, **values)
        elif current["origin"] != "user" or any(current[k] != v for k, v in values.items()):
            glossary.edit_entry(db, current["entry_id"], **values)
    if len(UnitContext.load(db, unit_id).blocks) != len(case["paragraphs"]):
        raise ValueError(f"case {case['id']}: the paragraphs did not import one to one")
    return unit_id


async def _judge_claims(ctx: EvalContext, rubric: tuple[str, str], label: str, source: str, rendering: str,
                        claims: list[dict[str, str]]) -> dict[str, bool]:
    profile = ctx.state.profile()
    version, body = rubric
    listed = "\n".join(f"- {c['id']}: {c['claim']}" for c in claims)
    user = (f"<source>\n{source}\n</source>\n\n<rendering>\n{rendering}\n</rendering>\n\n"
            f"<claims>\n{listed}\n</claims>\n\nDecide for every claim whether the rendering keeps it.")
    verdicts = []
    for family in ctx.judges:
        req = ModelRequest(
            purpose="eval_judge", model_family=family, model_resolved=ctx.judge_models[family],
            prompt_id="rubric_claims", prompt_version=version, profile_id=profile.id,
            profile_version=profile.version,
            params={"effort": ctx.config.get("judge_effort", "medium"), "max_tokens": 8000, "fallbacks": "none"},
            system=body, messages=[{"role": "user", "content": [{"type": "text", "text": user}]}],
            output_schema=CLAIMS_SCHEMA, input_hashes={"item": label}, meta={"kind": "eval_claims", "label": label})
        try:
            verdicts.append((await execute(ctx.state.db, ctx.state.client, req, pricing=ctx.state.pricing)).data)
        except (ModelError, InvalidOutput) as err:
            ctx.log(f"{label}: a judge failed: {err}")
            verdicts.append(None)
    return merge_claims(verdicts[0], verdicts[1], [c["id"] for c in claims])


async def run_case(ctx: EvalContext, case: dict[str, Any], unit_id: str, rubric: tuple[str, str]) -> dict[str, Any]:
    from philreader.checks.view import add_view_fields
    from philreader.glossary import service as glossary
    from philreader.render.chunk_render import render_batch

    db = ctx.state.db
    ready: set[str] = set()
    try:
        preread = await ensure_preread(ctx, unit_id)
        uc = UnitContext.load(db, unit_id)
        # Every chunk is requested each run: an unchanged request is served from the cache.
        for batch in uc.plan_batches(ctx.state.profile(), [c["id"] for c in uc.chunks]):
            ready |= set((await render_batch(ctx.state, uc, batch, preread, emit=lambda ev: None,
                                             purpose="eval_render")).ready)
    except ModelError as err:
        ctx.log(f"{case['id']}: {err.message}")
    uc = UnitContext.load(db, unit_id)
    entries = glossary.active_entries(db, uc.unit["document_id"])
    own = [(e.get("rendered_as") or e["term"], e.get("surface_forms") or [e["term"]]) for e in entries
           if e["origin"] == "user"]
    paragraphs = []
    for n, (spec, block) in enumerate(zip(case["paragraphs"], uc.blocks)):
        source = uc.block_text(block)
        chunks = uc.block_chunks(block["id"])
        rendered = bool(chunks) and all(c["id"] in ready for c in chunks)
        sentences, glossed, notes, flags, seen = [], [], [], set(), set()
        if rendered:
            for c in chunks:
                detail = renderings_repo.version_detail(db, uc.chunk(c["id"])["shown_version_id"])
                add_view_fields(ctx.state, uc, c["id"], detail, seen=seen)
                text_of = {s["id"]: s["text"] for s in detail["sentences"]}
                sentences += list(text_of.values())
                glossed += [text_of[g["rendered_sentence_id"]][g["r_start"]:g["r_end"]] for g in detail["glosses"]]
                chunk_source = uc.chunk_text(c["id"])
                notes += [{"kind": x["kind"], "words": chunk_source[x["start"]:x["end"]], "disputed": x["disputed"]}
                          for x in detail["notes"] if x["start"] is not None]
                flags |= set((quality_repo.get_quality(db, detail["id"]) or {}).get("flags", []))
        rendering = " ".join(sentences)
        # The case's locked terms that this paragraph uses count as required, too (SC-006).
        terms = list(spec.get("required_terms", []))
        terms += [t for t, forms in own if t not in terms and find_forms(forms, source)]
        score = score_paragraph(spec, source, rendering, glossed=glossed, entries=entries, terms=terms, notes=notes)
        if not rendered:
            score.update(overlap=None, length_ratio=None, forbidden_found=[])
        claims = spec.get("must_preserve", [])
        kept = {c["id"]: False for c in claims}
        if rendered and claims:
            kept = await _judge_claims(ctx, rubric, f"{case['id']}:{n + 1}", source, rendering, claims)
        paragraphs.append({"paragraph": n + 1, "rendered": rendered, "flags": sorted(flags), "claims": kept, **score})
    return {"id": case["id"], "paragraphs": paragraphs, "overall": totals(paragraphs)}


def estimate(ctx: EvalContext, cases: list[dict[str, Any]], units: list[str]) -> dict[str, float]:
    mid = sum(unit_estimate(ctx.state, unit_id)["est_usd_mid"] for unit_id in units)
    effort = THINKING_ALLOWANCE.get(ctx.config.get("judge_effort", "medium"), 1500)
    for case in cases:
        for p in case["paragraphs"]:
            if not p.get("must_preserve"):
                continue
            tokens = len(p["text"]) / 3.6 * 3 + 600
            for model in ctx.judge_models.values():
                price = price_for(ctx.state.pricing, model)
                mid += (tokens * price["input"] + (500 + effort) * price["output"]) / 1e6
    return {"low": round(mid * 0.7, 2), "high": round(mid * 1.3, 2)}


async def run_rendering_eval(ctx: EvalContext, *, yes: bool, case_path: Path | None = None,
                             ask: Callable[[str], str] = input, local_dir: Path = LOCAL_DIR) -> int:
    profile = ctx.state.profile()
    J.check_judge_families(profile.model.family, ctx.judges)
    cases = load_cases([case_path] if case_path else [ctx.eval_dir / "rendering_cases", local_dir])
    if not cases:
        ctx.log(f"No case file found{f' at {case_path}' if case_path else ''}.")
        return 1
    started = ctx.started_at = now_iso()
    await resolve_all(ctx)
    rubric = J.load_rubric(ctx.eval_dir / "rubric_claims.md")
    units = [_prepare(ctx, case) for case in cases]
    est = estimate(ctx, cases, units)
    ctx.log(f"Rendering evaluation of profile {profile.id} {profile.version}: {len(cases)} cases, "
            f"{sum(len(c['paragraphs']) for c in cases)} paragraphs. Renderer {ctx.state.resolver().current()}.")
    ctx.log(f"Estimated cost: ${est['low']:.2f} - ${est['high']:.2f} (cached items are free).")
    if not _confirm("Proceed? [y/N] ", yes, ask):
        return 3
    results = [await run_case(ctx, case, unit_id, rubric) for case, unit_id in zip(cases, units)]
    overall = totals([p for r in results for p in r["paragraphs"]])
    met = targets(overall)
    passed = all(met.values()) and overall["rendered"] == overall["paragraphs"]
    out = {"kind": "rendering", "date": datetime.now(UTC).strftime("%Y-%m-%d"), "started_at": started,
           "profile": {"id": profile.id, "version": profile.version},
           "prompts": {pid: profile.prompt(pid).version for pid in
                       ("preread", "render_philosophy", "render_output", "render_feedback", "render_repair")},
           "rubric_version": rubric[0],
           "models": {"renderer": ctx.state.resolver().current(), "judges": ctx.judge_models},
           "cost_usd": calls_repo.spent_since(ctx.state.db, started),
           "overall": overall, "targets": met, "passed": passed, "cases": results}
    path = _write(ctx.eval_dir / "results" / "rendering", out)
    ctx.log(f"Wrote {path}. {'PASSED' if passed else 'NOT PASSED'}: "
            + ", ".join(f"{name} {'ok' if ok else 'missed'}" for name, ok in met.items()))
    return 0 if passed else EXIT_BELOW


def _write(folder: Path, out: dict[str, Any]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{out['date']}-{out['profile']['id']}-{out['profile']['version']}"
    path, n = folder / f"{stem}.json", 1
    while path.exists():
        n += 1
        path = folder / f"{stem}-run{n}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    path.with_suffix(".md").write_text(_markdown(out), encoding="utf-8")
    return path


def _block(title: str, t: dict[str, Any]) -> list[str]:
    ratio = t["length_ratio"]
    return [f"## {title}", "",
            f"- Paragraphs rendered: {t['rendered']}/{t['paragraphs']}",
            f"- Must-preserve claims kept: {t['claims']['kept']}/{t['claims']['required']}",
            f"- Required terms present: {t['required_terms']['present']}/{t['required_terms']['required']}",
            f"- Required glosses present: {t['required_glosses']['present']}/{t['required_glosses']['required']}",
            f"- Expected notes present: {t['expected_notes']['present']}/{t['expected_notes']['required']}",
            f"- Forbidden substitutions found: {t['forbidden_found']}",
            f"- Median overlap with the source: "
            + ("n/a" if t["median_overlap"] is None else f"{t['median_overlap']:.0%}"),
            "- Length ratio: " + ("n/a" if ratio is None else
                                  f"{ratio['min']:.2f} to {ratio['max']:.2f} ({ratio['in_band']}/{ratio['of']} in "
                                  f"{LENGTH_BAND[0]}-{LENGTH_BAND[1]})"), ""]


def _markdown(out: dict[str, Any]) -> str:
    lines = [f"# Rendering evaluation: {out['profile']['id']} {out['profile']['version']} ({out['date']})", "",
             f"- Renderer: `{out['models']['renderer']}`",
             f"- Result: {'passed' if out['passed'] else 'not passed'} "
             f"({', '.join(n for n, ok in out['targets'].items() if not ok) or 'all targets met'})",
             f"- Estimated cost of this run: ${out['cost_usd']:.2f}", ""]
    lines += _block("Overall", out["overall"])
    for case in out["cases"]:
        lines += _block(f"Case {case['id']}", case["overall"])
        for p in case["paragraphs"]:
            lost = [i for i, kept in p["claims"].items() if not kept]
            lines.append(f"- Paragraph {p['paragraph']}: "
                         + ("not rendered" if not p["rendered"] else
                            f"overlap {'waived' if p['overlap'] is None else format(p['overlap'], '.0%')}, "
                            f"length {p['length_ratio']}, claims lost {', '.join(lost) or 'none'}, "
                            f"terms missing {len(p['required_terms']['missing'])}, "
                            f"glosses missing {len(p['required_glosses']['missing'])}, "
                            f"notes missing {len(p['expected_notes']['missing'])}, "
                            f"forbidden {len(p['forbidden_found'])}, flags {', '.join(p['flags']) or 'none'}"))
        lines.append("")
    return "\n".join(lines)
