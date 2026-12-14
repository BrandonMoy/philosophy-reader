"""Offline run of the evaluation runner with a scripted fake client (the live run is `philreader eval`)."""

import json
import re
import shutil

from philreader.evaluation import judges as J
from philreader.evaluation.runner import EvalContext, make_state, run_eval
from philreader.render.client import FakeModelClient
from tests.conftest import PROFILE_FAMILY, ROOT, TEST_MODEL

EVAL = ROOT / "eval"


def target_sections(text: str) -> dict[str, list[str]]:
    body = text.split("<target_chunks>")[1].split("</target_chunks>")[0]
    out = {}
    for part in body.strip().split("\n\n"):
        label = part.split(" ", 1)[0]
        out[label] = re.findall(r"\[(s\d+\.\d+)\] ", part)
    return out


def scripted(seeded_types: dict[str, str]):
    def respond(req):
        kind = req.meta.get("kind")
        if kind == "preread":
            text = req.messages[0]["content"][0]["text"]
            blocks = sorted(set(re.findall(r"\[(p\d+)[\] ]", text)), key=lambda b: int(b[1:]))
            return {"outline": [{"heading": "h", "summary": "s", "blocks": blocks}], "glossary": [],
                    "blocks": [{"block": b, "role_note": "Step", "background_topic": None} for b in blocks]}
        if kind in ("render", "render_repair") and req.purpose != "render_sentence":
            sections = target_sections(req.messages[0]["content"][1]["text"])
            return {"chunks": [{"chunk": lab, "sentences": [{"id": f"r{i + 1}", "text": f"Plain {s}.", "covers": [s]}
                                                            for i, s in enumerate(ss)], "terms": []}
                               for lab, ss in sections.items()]}
        if kind in ("render_sentence",) or req.purpose == "render_sentence":
            text = req.messages[0]["content"][1]["text"]
            m = re.search(r"Regenerate only rendered sentence (r\d+)\. Its replacement must restate exactly the "
                          r"source sentence\(s\) (s\d+\.\d+(?:, s\d+\.\d+)*)", text)
            label = req.meta["chunks"][0]
            return {"chunks": [{"chunk": label, "sentences": [{"id": m.group(1), "text": "Fresh wording.",
                                                               "covers": m.group(2).split(", ")}], "terms": []}]}
        if kind == "eval_judge":
            item_id = req.meta["label"]
            fails = {J.FLAW_TO_CRITERION[seeded_types[item_id]]} if item_id in seeded_types else set()
            return {"criteria": [{"id": c, "pass": c not in fails, "source_span": "", "rendering_span": "",
                                  "reason": "ok"} for c in J.CRITERIA]}
        return None
    return respond


def test_runner_end_to_end_offline(tmp_path, data_dir):
    eval_dir = tmp_path / "eval"
    (eval_dir / "passages").mkdir(parents=True)
    (eval_dir / "repair").mkdir()
    (eval_dir / "seeded").mkdir()
    shutil.copy(EVAL / "config.toml", eval_dir / "config.toml")
    shutil.copy(EVAL / "rubric.md", eval_dir / "rubric.md")
    passages = sorted((EVAL / "passages").glob("*.json"))[:3]
    for p in passages:
        shutil.copy(p, eval_dir / "passages" / p.name)
    rep = json.loads((EVAL / "repair" / "r3-uncovered.json").read_text(encoding="utf-8"))
    first = json.loads(passages[0].read_text(encoding="utf-8"))
    from tests.fixtures.scenarios import _ensure_path  # noqa: F401  (scenario module importable)
    from eval.tools.build_repair import RULES, target_chunk  # type: ignore
    from philreader.render.profiles import load_profile

    label, sents = target_chunk(first, load_profile(ROOT / "profiles", "philosophy"))
    rule = next(r for r in RULES if r[0] == "r3-uncovered")
    rep.update({"passage": first["id"], "chunk": label, "output": rule[2](label, sents)})
    (eval_dir / "repair" / "r3-uncovered.json").write_text(json.dumps(rep), encoding="utf-8")
    types = {}
    for n, t in enumerate(["dropped_hedge", "added_example"]):
        sid = f"seed-x{n}-{t}"
        types[sid] = t
        item = {"id": sid, "source": [{"id": "a", "label": "s1.1", "text": "Perhaps it is."}],
                "rendering": [{"id": "c1.1.1", "text": f"It is ({t}).", "covers": ["a"], "covers_labels": ["s1.1"]}],
                "glossary": [], "context": ""}
        (eval_dir / "seeded" / f"{sid}.json").write_text(json.dumps({"id": sid, "type": t, "item": item}),
                                                          encoding="utf-8")

    client = FakeModelClient()
    client.responders.append(scripted(types))
    state = make_state(client, "philosophy", data_dir=data_dir)
    version, body = J.load_rubric(eval_dir / "rubric.md")
    logs = []
    ctx = EvalContext(state=state, config=J and __import__("tomllib").loads((eval_dir / "config.toml").read_text()),
                      eval_dir=eval_dir, judges=list(__import__("tomllib").loads((eval_dir / "config.toml").read_text())["judges"]), rubric_version=version, rubric_body=body,
                      log=logs.append)
    import asyncio

    code = asyncio.run(run_eval(ctx, limit=None, timing=True, yes=True))
    state.db.close()
    results_files = sorted((eval_dir / "results").glob("*.json"))
    assert code == 0, (logs, [json.loads(f.read_text(encoding="utf-8"))["gates"] for f in results_files],
                       [json.loads(f.read_text(encoding="utf-8"))["catch_rates"] for f in results_files])
    results = sorted((eval_dir / "results").glob("*.json"))
    assert len(results) == 1
    summary = json.loads(results[0].read_text(encoding="utf-8"))
    assert summary["shares"] == {"initial": 1.0, "sentence": 1.0, "repaired": 1.0}
    assert summary["counts"] == {"initial": 3, "sentence": 3, "repaired": 1}
    assert summary["gates"]["passed"] is True
    assert summary["catch_rates"][ctx.judges[0]]["overall"] == 1.0
    assert summary["models"]["renderer"] == TEST_MODEL
    assert PROFILE_FAMILY not in summary["models"]["judges"] and len(summary["models"]["judges"]) == 2
    assert results[0].name.endswith("-philosophy-1.2.0.json")
    md = results[0].with_name(results[0].name[:-5] + ".md").read_text(encoding="utf-8")
    assert "Judge gates" in md and "PASSED" in md
    # Judges never see each other's verdicts and are never the renderer's family.
    judge_reqs = [r for r in client.requests if r.purpose == "eval_judge"]
    assert {r.model_resolved for r in judge_reqs} == {f"claude-{j}-5-5" for j in summary["models"]["judges"]}
    assert all('"criteria"' not in r.messages[0]["content"][0]["text"] for r in judge_reqs)
    # A second run is served from the cache: no new requests.
    n = len(client.requests)
    state2 = make_state(client, "philosophy", data_dir=data_dir)
    ctx.state = state2
    assert asyncio.run(run_eval(ctx, limit=None, timing=False, yes=True)) == 0
    state2.db.close()
    assert len(client.requests) == n


def test_refuses_judge_equal_to_renderer(tmp_path, data_dir):
    import asyncio

    import pytest

    state = make_state(FakeModelClient(), "philosophy", data_dir=data_dir)
    ctx = EvalContext(state=state, config={}, eval_dir=EVAL, judges=[PROFILE_FAMILY, "haiku" if PROFILE_FAMILY != "haiku" else "opus"])
    with pytest.raises(ValueError):
        asyncio.run(run_eval(ctx, limit=1, timing=False, yes=True))
    state.db.close()
