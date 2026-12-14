"""The source-repair evaluation wiring, run offline with an answer-key responder (the live run is the owner's)."""

import asyncio
import json
import shutil

from philreader.evaluation.runner import EVAL_DIR, EvalContext, make_state
from philreader.evaluation.source_repair_eval import run_source_repair_eval
from philreader.render.client import FakeModelClient
from tests.integration.repair_helpers import SENTENCE


def answer_key_responder(cases):
    items = [it for c in cases for it in c["items"] if it["kind"] in ("misread", "run_together", "stray_symbol", "case_flip")]

    def responder(req):
        if req.purpose != "repair":
            return None
        text = req.messages[0]["content"][0]["text"]
        proposals = []
        for label, sentence in SENTENCE.findall(text):
            for it in items:
                if sentence.count(it["damaged"]) == 1:
                    proposals.append({"sentence": label, "original": it["damaged"], "replacement": it["correct"],
                                      "kind": "misread" if it["kind"] == "case_flip" else it["kind"], "confidence": "confident"})
        return {"response": {"proposals": proposals}, "usage": {"input_tokens": 1000, "output_tokens": 300}}
    return responder


def test_offline_run_writes_results_and_scores_the_answer_key(tmp_path):
    eval_dir = tmp_path / "eval"
    shutil.copytree(EVAL_DIR / "source_repair", eval_dir / "source_repair")
    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((eval_dir / "source_repair").glob("*.json"))]
    client = FakeModelClient()
    client.responders.append(answer_key_responder(cases))
    state = make_state(client, "philosophy", data_dir=tmp_path / "data")
    ctx = EvalContext(state=state, config={}, eval_dir=eval_dir, judges=[], log=lambda m: None)
    try:
        code = asyncio.run(run_source_repair_eval(ctx, limit=3, yes=True))
    finally:
        state.db.close()
    results = sorted((eval_dir / "results").glob("*source-repair*.json"))
    assert len(results) == 1 and results[0].with_suffix(".md").exists()
    out = json.loads(results[0].read_text(encoding="utf-8"))
    s = out["summary"]
    assert out["repair_prompt_version"] and out["model"] and len(out["cases"]) == 3
    assert s["errors"] > 0 and s["fix_rate"] > 0.8 and s["false_change_rate"] < 0.005 and s["protected_changed"] == []
    assert code in (0, 1)
