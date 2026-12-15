"""The rendering evaluation: case files, scoring, and the report (specs/003 research R9, T051). Offline."""

import asyncio
import json
import tomllib

import pytest

from philreader.evaluation import rendering_eval as RE
from philreader.evaluation.runner import EvalContext, make_state
from philreader.render.client import FakeModelClient
from tests.conftest import ROOT

SOURCE = ("Those who farm say colo of a field, and the facticity of that field is plain to any person who has "
          "ever tended it through a whole year.")
GOOD = ("Farmers have their own verb, colo, for ground they look after. Anybody who has kept such ground over "
        "twelve months meets its facticity: it is simply there already, before they decide anything about it.")

CASE = """
id: synthetic-one
title: A synthetic case
glossary:
  - term: facticity
    gloss: the fact of already being there
paragraphs:
  - text: >-
      {source}
    must_preserve:
      - id: c1
        claim: Farmers use a particular verb for a field.
      - id: c2
        claim: Someone who has tended a field knows it is there.
    required_terms: [facticity]
    required_glosses: [facticity, colo]
    forbidden_substitutions:
      - source: facticity
        forbidden: factuality
"""


def case_text(source=SOURCE, **replace):
    text = CASE.format(source=source)
    for old, new in replace.items():
        text = text.replace(old, new)
    return text


def write(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


def test_the_packaged_schema_is_the_contract():
    packaged = (ROOT / "src/philreader/evaluation/schemas/eval-case.schema.json").read_text(encoding="utf-8")
    contract = (ROOT / "specs/003-rendering-quality/contracts/eval-case.schema.json").read_text(encoding="utf-8")
    assert json.loads(packaged) == json.loads(contract)


def test_cases_load_from_both_folders_with_awkward_names(tmp_path):
    public, local = tmp_path / "eval ü" / "rendering_cases", tmp_path / "local cases ß"
    write(public, "a case.yaml", case_text())
    write(local, "§ 12 — Heidegger.yaml", case_text(**{"synthetic-one": "local-two"}))
    assert [c["id"] for c in RE.load_cases([public, local])] == ["synthetic-one", "local-two"]
    assert [c["id"] for c in RE.load_cases([public / "a case.yaml"])] == ["synthetic-one"]


@pytest.mark.parametrize("broken", [
    case_text(**{"id: synthetic-one": "id: Not Valid"}),
    case_text(**{"required_terms:": "needed_terms:"}),
    case_text(**{"id: c1": "number: c1"}),
    "id: empty\nparagraphs: []\n",
    "- a list\n",
])
def test_an_invalid_case_is_refused(tmp_path, broken):
    write(tmp_path, "bad.yaml", broken)
    with pytest.raises(ValueError, match="bad.yaml"):
        RE.load_cases([tmp_path])


def test_deterministic_scores():
    spec = {"required_terms": ["facticity", "Being"], "required_glosses": ["facticity", "colo"],
            "forbidden_substitutions": [{"source": "facticity", "forbidden": "factuality"},
                                        {"source": "Being", "forbidden": "being"}]}
    s = RE.score_paragraph(spec, "Being has its facticity.", "Factuality is part of what it is to exist.",
                           glossed=["colo"], entries=[])
    assert s["required_terms"] == {"required": 2, "present": 0, "missing": [0, 1]}
    assert s["required_glosses"] == {"required": 2, "present": 1, "missing": [0]}
    assert s["forbidden_found"] == [0]               # "Factuality" at the start of a sentence counts
    assert set(s) >= {"overlap", "waiver", "length_ratio"}


def test_a_word_the_source_itself_uses_is_not_a_substitution():
    spec = {"forbidden_substitutions": [{"source": "primordially", "forbidden": "originally"}]}
    source = "It was originally said, and it is primordially so."
    assert RE.score_paragraph(spec, source, "People originally said so.", glossed=[], entries=[])["forbidden_found"] == []
    twice = "People originally said it, and it is originally so."
    assert RE.score_paragraph(spec, source, twice, glossed=[], entries=[])["forbidden_found"] == [0]


def test_expected_notes_need_a_note_of_an_allowed_kind_on_those_words():
    spec = {"expected_notes": [{"kind": "term_sense", "words": "facticity"},
                               {"kind": "ambiguity|term_sense", "words": "a whole year"},
                               {"kind": "etymology", "words": "colo", "disputed": True},
                               {"kind": "scare_quotes", "words": "field"}]}
    notes = [{"kind": "term_sense", "words": "the facticity", "disputed": False},
             {"kind": "ambiguity", "words": "year", "disputed": False},
             {"kind": "etymology", "words": "colo", "disputed": False},      # not marked disputed
             {"kind": "term_sense", "words": "field", "disputed": False}]    # the wrong kind
    s = RE.score_paragraph(spec, SOURCE, GOOD, glossed=[], entries=[], notes=notes)
    assert s["expected_notes"] == {"required": 4, "present": 2, "missing": [2, 3]}


def test_an_unknown_note_kind_is_refused(tmp_path):
    write(tmp_path, "bad.yaml", case_text() + "    expected_notes:\n      - kind: summary\n        words: colo\n")
    with pytest.raises(ValueError, match="expected_notes"):
        RE.load_cases([tmp_path])


def test_a_claim_is_kept_only_if_both_judges_say_so():
    one = {"claims": [{"id": "c1", "kept": True, "reason": ""}, {"id": "c2", "kept": True, "reason": ""}]}
    two = {"claims": [{"id": "c1", "kept": True, "reason": ""}, {"id": "c2", "kept": False, "reason": ""}]}
    assert RE.merge_claims(one, two, ["c1", "c2", "c3"]) == {"c1": True, "c2": False, "c3": False}


def scripted(rendering, notes=()):
    def respond(req):
        kind = req.meta.get("kind")
        if kind == "preread":
            return {"outline": [{"heading": "h", "summary": "s", "blocks": ["p1"]}], "glossary": [],
                    "blocks": [{"block": "p1", "role_note": "r", "background_topic": None}]}
        if kind == "eval_claims":
            return {"claims": [{"id": "c1", "kept": True, "reason": "quoted words"},
                               {"id": "c2", "kept": True, "reason": ""}]}
        if kind in ("render", "render_feedback"):
            if rendering is None:
                return {"chunks": []}
            term = {"entry": "g1", "rendered_sentence": "r1", "rendered": "facticity", "source_sentence": "s1.1",
                    "source": "facticity"}
            note = {"rendered_sentence": "r1", "rendered": "colo", "source_sentence": "s1.1", "source": "colo",
                    "gloss": "Latin: I cultivate"}
            return {"chunks": [{"chunk": "c1.1", "sentences": [{"id": "r1", "text": rendering, "covers": ["s1.1"]}],
                                "terms": [term], "glosses": [note],
                                "role_in_paragraph": "", "notes": list(notes)}]}
        return None
    return respond


def run(tmp_path, data_dir, rendering, notes=(), extra="", **replace):
    eval_dir = tmp_path / "eval"
    write(eval_dir / "rendering_cases", "one.yaml", case_text(**replace) + extra)
    for name in ("config.toml", "rubric_claims.md"):
        (eval_dir / name).write_bytes((ROOT / "eval" / name).read_bytes())
    client = FakeModelClient()
    client.responders.append(scripted(rendering, notes))
    state = make_state(client, "philosophy", data_dir=data_dir)
    config = tomllib.loads((eval_dir / "config.toml").read_text(encoding="utf-8"))
    ctx = EvalContext(state=state, config=config, eval_dir=eval_dir, judges=list(config["judges"]), log=lambda m: None)
    code = asyncio.run(RE.run_rendering_eval(ctx, yes=True, local_dir=tmp_path / "none"))
    state.db.close()
    written = sorted((eval_dir / "results" / "rendering").glob("*.json"))
    assert len(written) == 1
    return code, json.loads(written[0].read_text(encoding="utf-8")), written[0], client


def test_the_report_scores_each_paragraph_and_overall(tmp_path, data_dir):
    code, report, path, client = run(tmp_path, data_dir, GOOD)
    assert code == 0, report
    paragraph = report["cases"][0]["paragraphs"][0]
    assert paragraph["rendered"] and paragraph["required_glosses"]["present"] == 2
    assert paragraph["claims"] == {"c1": True, "c2": True} and paragraph["forbidden_found"] == []
    overall = report["overall"]
    assert overall["claims"] == {"required": 2, "kept": 2} and overall["required_terms"] == {"required": 1, "present": 1}
    assert overall["median_overlap"] <= 0.40
    assert report["cases"][0]["overall"]["median_overlap"] == overall["median_overlap"]
    assert set(report["targets"]) == {"forbidden", "glosses", "overlap", "length", "claims", "terms", "notes"}
    # Ids and numbers only: no passage, rendering, or judge wording.
    for file in (path, path.with_suffix(".md")):
        written = file.read_text(encoding="utf-8")
        for words in ("farm say", "their own verb", "particular verb", "quoted words", "facticity"):
            assert words not in written, (file.name, words)
    # The case's entry counts as the reader's own, so the pre-read cannot change it.
    assert any('"facticity"' in str(r.messages) or "facticity" in str(r.messages) for r in client.requests)


def test_the_report_counts_expected_notes_without_their_words(tmp_path, data_dir):
    extra = ("    expected_notes:\n      - kind: etymology\n        words: colo\n        disputed: true\n"
             "      - kind: term_sense\n        words: tended\n")
    note = {"kind": "etymology", "source_sentence": "s1.1", "source": "colo", "text": "An island of a root.",
            "disputed": True, "ref_hint": ""}
    code, report, path, _ = run(tmp_path, data_dir, GOOD, notes=[note], extra=extra)
    assert code == 5 and not report["targets"]["notes"]
    assert report["cases"][0]["paragraphs"][0]["expected_notes"] == {"required": 2, "present": 1, "missing": [1]}
    assert report["overall"]["expected_notes"] == {"required": 2, "present": 1}
    for file in (path, path.with_suffix(".md")):
        written = file.read_text(encoding="utf-8")
        assert "tended" not in written and "island of a root" not in written
    assert "Expected notes present: 1/2" in path.with_suffix(".md").read_text(encoding="utf-8")


def test_a_near_copy_misses_the_targets(tmp_path, data_dir):
    code, report, _, _ = run(tmp_path, data_dir, SOURCE)
    assert code == 5 and not report["targets"]["overlap"]


def test_a_case_that_renders_nothing_fails(tmp_path, data_dir):
    code, report, _, _ = run(tmp_path, data_dir, None)
    assert code == 5
    assert report["cases"][0]["paragraphs"][0]["rendered"] is False and report["passed"] is False
