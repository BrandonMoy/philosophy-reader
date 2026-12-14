"""Shared helpers for repair tests: hand-authored cases and an answer-key responder."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

CASES = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "recordings" / "repair_cases.json").read_text(encoding="utf-8"))
SENTENCE = re.compile(r"^\[(s\d+\.\d+)\] (.*)$", re.MULTILINE)


def case_responder(name: str, calls: list | None = None):
    def responder(req):
        if req.purpose != "repair":
            return None
        if calls is not None:
            calls.append(req)
        return {"response": CASES["cases"][name], "usage": {"input_tokens": 400, "output_tokens": 60}}
    return responder


def key_responder(key_path: Path, calls: list | None = None):
    """Answers from the damaged fixture's answer key: every key item whose damaged string appears in a sentence."""
    key = json.loads(Path(key_path).read_text(encoding="utf-8"))
    items = [it for para in key for it in para["items"] if it["kind"] in ("misread", "run_together", "stray_symbol")]

    def responder(req):
        if req.purpose != "repair":
            return None
        if calls is not None:
            calls.append(req)
        text = req.messages[0]["content"][0]["text"]
        proposals = []
        for label, sentence in SENTENCE.findall(text):
            for it in items:
                if it["damaged"] in sentence and sentence.count(it["damaged"]) == 1:
                    proposals.append({"sentence": label, "original": it["damaged"], "replacement": it["correct"],
                                      "kind": it["kind"], "confidence": "confident"})
        return {"response": {"proposals": proposals}, "usage": {"input_tokens": 900, "output_tokens": 200}}
    return responder


def import_cases_text(client, title="Damaged pasted text") -> str:
    r = client.post("/api/documents/text", json={"title": title, "text": CASES["text"]})
    assert r.status_code == 201, r.text
    return r.json()["document"]["id"]


def run_repair(client, doc_id, pages=None, timeout=15):
    est = client.post(f"/api/documents/{doc_id}/repair/estimate", json={"pages": pages} if pages else {})
    assert est.status_code == 200, est.text
    r = client.post(f"/api/documents/{doc_id}/repair", json={"estimate_id": est.json()["estimate_id"]})
    assert r.status_code == 202, r.text
    return est.json(), wait_repair(client, doc_id, timeout)


def wait_repair(client, doc_id, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        events = [json.loads(l) for l in client.get(f"/api/documents/{doc_id}/repair/stream").text.splitlines() if l.strip()]
        jobs = [e for e in events if e["type"] == "repair_job" and e["status"] in ("done", "partial")]
        if jobs:
            return events
        time.sleep(0.05)
    raise AssertionError("repair did not finish")
