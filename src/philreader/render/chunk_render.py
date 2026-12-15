"""Pass 2: per-chunk rendering with validation, one repair attempt, and one quality retry.

An output is stored as a RenderingVersion only after it validates (research R9, R10). On a first
failure one repair request is sent with the validator's errors; on a second failure the chunk is
marked ``failed`` with a plain-language reason and nothing is stored (the raw output stays in the
call log).

A stored version is then checked locally (specs/003). A version that fails is retried once with
feedback; the retry is shown if it aligns, otherwise the first one is shown, flagged. A row is not
marked ready before that outcome is decided, and its results are written once, when it is.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from philreader.checks import overlap
from philreader.checks.feedback import problem_lines
from philreader.checks.run import Checker
from philreader.db.repo import chunks as chunks_repo
from philreader.db.repo import quality_checks as quality_repo
from philreader.db.repo import renderings as renderings_repo
from philreader.render.alignment import ValidationResult, validate_batch
from philreader.render.cache import InvalidOutput, execute
from philreader.render.client import ModelError
from philreader.render.partial_json import parse_partial
from philreader.render.prompts import INSTRUCTIONS, ChunkRequest, UnitContext, build_chunk_request
from philreader.render.terms import ANNOTATION_FIELDS

Emit = Callable[[dict[str, Any]], None]
PARTIAL_EVERY = 160


@dataclass
class BatchResult:
    ready: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    cost_usd: float = 0.0


def relative_detail(state, uc: UnitContext, chunk_id: str, detail: dict[str, Any]) -> dict[str, Any]:
    """What a version looks like to the reading view: chunk-relative term offsets, check flags, glosses."""
    from philreader.checks.view import add_view_fields
    from philreader.repair.effective import effective_block, localize_terms

    add_view_fields(state, uc, chunk_id, detail)
    localize_terms(effective_block(uc.db, uc.chunk(chunk_id)["block_id"]), detail["terms"], *uc.chunk_span(chunk_id))
    return detail


def failure_reason(errors: list[str]) -> str:
    first = errors[0] if errors else "unknown problem"
    more = f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""
    return f"The rendering failed the alignment check twice: {first}{more}. Retry to request a new rendering."


def _glossary_for(state, uc: UnitContext, chunk_ids: list[str]) -> list[dict[str, Any]]:
    from philreader.glossary import service as glossary

    texts = [uc.context(c).surrounding_text for c in chunk_ids]
    return glossary.relevant_entries(state.db, uc.unit["document_id"], texts)


@dataclass
class Accepted:
    """One row's output that passed alignment."""
    chunk_id: str
    result: ValidationResult
    call_id: str
    item: dict[str, Any]                 # the model's chunk entry, sent back as the prior output of a retry
    request_info: dict[str, Any]


def _accepted(uc: UnitContext, results: dict[str, ValidationResult], chunk_ids: list[str], call_id: str,
              data: Any, request_info: dict[str, Any]) -> list[Accepted]:
    by_label = {uc.chunk_label(c): c for c in chunk_ids}
    chunks = data.get("chunks") if isinstance(data, dict) else None
    items = {c.get("chunk"): c for c in chunks or [] if isinstance(c, dict)}
    return [Accepted(by_label[label], res, call_id, items[label], request_info)
            for label, res in results.items() if res.ok and label in by_label]


def _insert(state, uc: UnitContext, a: Accepted, preread_id: str | None, request_info: dict[str, Any],
            based_on: str | None = None) -> str:
    return renderings_repo.insert_rendering_version(
        state.db, chunk_id=a.chunk_id, author="ai", request=request_info, sentences=a.result.sentences,
        preread_version_id=preread_id, provenance_call_id=a.call_id, terms=a.result.terms,
        based_on_version_id=based_on, source_text_sha256=uc.chunk_text_sha(a.chunk_id),
        annotations=a.result.annotations, role_in_paragraph=a.result.role, notes=a.result.notes)["id"]


def _check(state, checker: Checker, a: Accepted) -> dict[str, Any]:
    return checker.check(a.chunk_id, sentences=a.result.sentences,
                         attached={t["entry_id"] for t in a.result.terms}, annotations=a.result.annotations,
                         unplaced=a.result.unplaced, dropped_notes=a.result.dropped_notes,
                         instructions_version=state.profile().prompt(INSTRUCTIONS).version)


def _publish(state, uc: UnitContext, chunk_id: str, version_id: str, emit: Emit) -> None:
    chunks_repo.mark_ready(state.db, chunk_id, version_id)
    emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "ready", "reason": None})
    emit({"type": "chunk_ready", "chunk_id": chunk_id,
          "shown_version": relative_detail(state, uc, chunk_id,
                                           renderings_repo.version_detail(state.db, version_id))})


def _problems(uc: UnitContext, failing: list[tuple[str, dict[str, Any]]]) -> list[str]:
    """Feedback lines for ``(chunk_id, quality)``; prefixed with the chunk label when there are several."""
    lines = []
    for chunk_id, quality in failing:
        labels = {s["id"]: s["label"] for s in uc.chunk_sentences(chunk_id)}
        prefix = f"{uc.chunk_label(chunk_id)}: " if len(failing) > 1 else ""
        lines += [prefix + line for line in problem_lines(quality, labels)]
    return lines


async def _settle(state, uc: UnitContext, accepted: list[Accepted], preread_id: str | None, emit: Emit,
                  result: BatchResult, retry_request, attempt) -> None:
    """Check each accepted row; publish the clean ones; retry the failing ones once, together."""
    if not accepted:
        return
    checker = Checker(state, uc)
    failing: list[tuple[Accepted, str, dict[str, Any]]] = []
    for a in accepted:
        version_id = _insert(state, uc, a, preread_id, a.request_info)
        quality = _check(state, checker, a)
        if quality["flags"]:
            failing.append((a, version_id, quality))
        else:
            checker.store(version_id, quality)
            _publish(state, uc, a.chunk_id, version_id, emit)
            result.ready.append(a.chunk_id)
    if not failing:
        return

    def show_first(a: Accepted, version_id: str, quality: dict[str, Any], **extra: Any) -> None:
        checker.store(version_id, {**quality, **extra})
        _publish(state, uc, a.chunk_id, version_id, emit)
        result.ready.append(a.chunk_id)

    ids = [a.chunk_id for a, _, _ in failing]
    cr = retry_request(ids, {"chunks": [a.item for a, _, _ in failing]},
                       _problems(uc, [(a.chunk_id, q) for a, _, q in failing]))
    try:
        res, call_id, data = await attempt(cr)
    except ModelError:
        for a, version_id, quality in failing:
            show_first(a, version_id, quality, flags=quality["flags"] + ["unverified"])
        return
    retried = {r.chunk_id: r for r in _accepted(uc, res, ids, call_id, data, {})}
    for a, version_id, quality in failing:
        retry = retried.get(a.chunk_id)
        if retry is None:
            show_first(a, version_id, quality, retried=True)
            continue
        info = {**a.request_info, "kind": "quality_retry"}
        retry_id = _insert(state, uc, retry, preread_id, info, based_on=version_id)
        checker.store(version_id, {**quality, "retried": True})
        checker.store(retry_id, _check(state, checker, retry))
        _publish(state, uc, a.chunk_id, retry_id, emit)
        result.ready.append(a.chunk_id)


async def render_batch(state, uc: UnitContext, chunk_ids: list[str], preread: dict[str, Any] | None, *,
                       emit: Emit, preset: str | None = None, hint: str | None = None, variant: int | None = None,
                       request_kind: str = "initial", on_first_token: Callable[[], None] | None = None,
                       purpose: str | None = None) -> BatchResult:
    """Render one request's worth of chunks (one chunk, or a batch of short neighbours)."""
    db = state.db
    profile = state.profile()
    model = state.resolver().current()
    result = BatchResult()
    labels = {uc.chunk_label(c): c for c in chunk_ids}

    def fail_all(reason: str, ids: list[str] | None = None) -> None:
        for cid in ids or chunk_ids:
            chunks_repo.set_status(db, cid, "failed", reason)
            emit({"type": "chunk_status", "chunk_id": cid, "status": "failed", "reason": reason})
            result.failed[cid] = reason

    if model is None:
        fail_all("No model has been resolved yet; connect to the internet and try again.")
        return result

    glossary = _glossary_for(state, uc, chunk_ids)
    request_info = {"kind": request_kind}
    for k, v in (("preset", preset), ("hint", hint), ("variant", variant)):
        if v not in (None, ""):
            request_info[k] = v

    async def attempt(cr: ChunkRequest) -> tuple[dict[str, ValidationResult], str, Any]:
        buf: list[str] = []
        seen = {"first": False, "parsed": 0}

        async def on_text(delta: str) -> None:
            if not seen["first"]:
                seen["first"] = True
                for cid in chunk_ids:
                    if cid in result.ready or cid not in cr.chunk_ids:
                        continue
                    chunks_repo.set_status(db, cid, "streaming")
                    emit({"type": "chunk_status", "chunk_id": cid, "status": "streaming", "reason": None})
                if on_first_token is not None:
                    on_first_token()
            buf.append(delta)
            text = "".join(buf)
            if len(text) - seen["parsed"] < PARTIAL_EVERY:
                return
            seen["parsed"] = len(text)
            obj = parse_partial(text)
            for item in (obj or {}).get("chunks", []) if isinstance(obj, dict) else []:
                if isinstance(item, dict) and item.get("chunk") in labels:
                    texts = [s.get("text", "") for s in item.get("sentences", []) if isinstance(s, dict)]
                    emit({"type": "chunk_partial", "chunk_id": labels[item["chunk"]],
                          "sentences": [t for t in texts if isinstance(t, str)]})

        def validate(data: Any) -> list[str]:
            res, batch_errors = validate_batch(cr.contexts, cr.glossary, data)
            return batch_errors + [e for r in res.values() for e in r.errors]

        try:
            outcome = await execute(db, state.client, cr.request, pricing=state.pricing, on_text=on_text,
                                    validate=validate)
            result.cost_usd += outcome.cost_usd
            res, _ = validate_batch(cr.contexts, cr.glossary, outcome.data)
            return res, outcome.call_id, outcome.data
        except InvalidOutput as inv:
            result.cost_usd += inv.cost_usd
            res, batch_errors = validate_batch(cr.contexts, cr.glossary, inv.data)
            return res, inv.call_id, inv.data

    cr = build_chunk_request(profile, model, uc, chunk_ids, preread, glossary, preset=preset, hint=hint,
                             variant=variant, purpose=purpose)
    preread_id = (preread or {}).get("id")
    def retry_request(ids: list[str], prior: Any, problems: list[str]) -> ChunkRequest:
        return build_chunk_request(profile, model, uc, ids, preread, glossary, preset=preset, hint=hint,
                                   variant=variant, feedback=(prior, problems))

    accepted: list[Accepted] = []
    try:
        res, call_id, data = await attempt(cr)
        accepted = _accepted(uc, res, chunk_ids, call_id, data, request_info)
        bad = {lab: r for lab, r in res.items() if not r.ok}
        if bad:
            errors = [e for r in bad.values() for e in r.errors]
            rep = build_chunk_request(profile, model, uc, chunk_ids, preread, glossary, preset=preset, hint=hint,
                                      variant=variant, repair=(data, errors))
            try:
                res2, call2, data2 = await attempt(rep)
            except ModelError as err:
                fail_all(err.message, [labels[lab] for lab in bad])
            else:
                res2 = {lab: r for lab, r in res2.items() if lab in bad}
                accepted += _accepted(uc, res2, chunk_ids, call2, data2, {**request_info, "repaired": True})
                for lab, r in res2.items():
                    if not r.ok:
                        fail_all(failure_reason(r.errors), [labels[lab]])
        await _settle(state, uc, accepted, preread_id, emit, result, retry_request, attempt)
    except ModelError as err:
        fail_all(err.message, [c for c in chunk_ids if c not in result.ready])
    return result


def next_variant(state, chunk_id: str) -> int:
    used = renderings_repo.used_variants(state.db, chunk_id)
    n = 1
    while n in used:
        n += 1
    return n


async def regenerate(state, chunk_id: str, *, emit: Emit, preset: str | None = None, hint: str | None = None,
                     variant: int | None = None, request_kind: str = "regenerate") -> BatchResult:
    """Regenerate one chunk. The shown version stays visible until the new one validates."""
    chunk = chunks_repo.get_chunk(state.db, chunk_id)
    uc = UnitContext.load(state.db, chunk["reading_unit_id"])
    if not preset and not hint and variant is None and request_kind == "regenerate":
        variant = next_variant(state, chunk_id)
    preread = (renderings_repo.latest_preread(state.db, uc.unit["id"], status="ready")
               or renderings_repo.latest_preread(state.db, uc.unit["id"]))
    chunks_repo.set_status(state.db, chunk_id, "pending")
    emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "pending", "reason": None})
    return await render_batch(state, uc, [chunk_id], preread, emit=emit, preset=preset, hint=hint,
                              variant=variant, request_kind=request_kind)


# --- single-sentence regeneration -----------------------------------------------------------------

def validate_sentence_output(sr, output: Any) -> tuple[list[str], dict[str, Any] | None]:
    """Splice the replacement into the version and validate the whole chunk (rules 1-6).

    Returns errors, or the spliced result: ``{sentences, terms}`` ready to store."""
    from philreader.render.alignment import validate_rendering

    label = sr.context.label
    chunks = output.get("chunks") if isinstance(output, dict) else None
    items = [c for c in chunks or [] if isinstance(c, dict) and c.get("chunk") == label]
    if len(items) != 1:
        return [f"{label}: return exactly one chunk entry labelled {label}"], None
    item = items[0]
    new = item.get("sentences")
    if not isinstance(new, list) or not new:
        return [f"{label}: no replacement sentence"], None
    by_label = {s.label: s for s in sr.context.sentences}
    target = sr.version["sentences"][sr.target_index]
    allowed = {s.label for s in sr.context.sentences if s.id in target["covers"]}
    errors, covered = [], set()
    for s in new:
        covers = set(s.get("covers") or []) if isinstance(s, dict) else set()
        extra = covers - allowed
        if extra:
            errors.append(f"{label}: the replacement may only cover {', '.join(sorted(allowed))}, "
                          f"not {', '.join(sorted(extra))}")
        covered |= covers
    missing = allowed - covered
    if missing:
        errors.append(f"{label}: the replacement must cover {', '.join(sorted(missing))}")
    if errors:
        return errors, None
    old = sr.version["sentences"]
    labels_of = {s.id: s.label for s in sr.context.sentences}
    full = [{"id": f"k{i}", "text": s["text"], "covers": [labels_of[c] for c in s["covers"]]}
            for i, s in enumerate(old[:sr.target_index])]
    new_ids = {}
    for j, s in enumerate(new):
        nid = f"n{j}"
        new_ids[str(s.get("id"))] = nid
        full.append({"id": nid, "text": s.get("text"), "covers": list(s.get("covers") or [])})
    full += [{"id": f"k{sr.target_index + 1 + i}", "text": s["text"], "covers": [labels_of[c] for c in s["covers"]]}
             for i, s in enumerate(old[sr.target_index + 1:])]
    # Annotations are taken for the replacement only; the untouched sentences keep the ones they have.
    annotations = {name: [{**a, "rendered_sentence": new_ids[str(a["rendered_sentence"])]}
                          for a in item.get(name) or []
                          if isinstance(a, dict) and str(a.get("rendered_sentence")) in new_ids]
                   for name in ANNOTATION_FIELDS}
    annotations.update({name: item.get(name) or [] for name in ("ordinary_sense", "not_foreign")})
    terms = []
    for t in item.get("terms") or []:
        if isinstance(t, dict) and str(t.get("rendered_sentence")) in new_ids:
            terms.append({**t, "rendered_sentence": new_ids[str(t["rendered_sentence"])]})
        elif isinstance(t, dict):
            errors.append(f"{label}: term occurrence refers to {t.get('rendered_sentence')}, which is not a "
                          f"replacement sentence")
    if errors:
        return errors, None
    res = validate_rendering(sr.context, sr.glossary,
                             {"chunk": label, "sentences": full, "terms": terms, **annotations})
    if not res.ok:
        return res.errors, None
    # Authors: replacement sentences are AI; untouched sentences keep theirs.
    n_new = len(new)
    sentences = []
    for i, s in enumerate(res.sentences):
        if sr.target_index <= i < sr.target_index + n_new:
            sentences.append({**s, "author": "ai"})
        else:
            src = old[i] if i < sr.target_index else old[i - n_new + 1]
            sentences.append({**s, "author": src["author"]})
    # Carry untouched sentences' term occurrences (same text, same offsets).
    carried = []
    for t in sr.version["terms"]:
        i = next(k for k, s in enumerate(old) if s["id"] == t["rendered_sentence_id"])
        if i == sr.target_index:
            continue
        new_index = i if i < sr.target_index else i + n_new - 1
        carried.append({"entry_id": t["entry_id"], "entry_version_id": t["entry_version_id"],
                        "sentence_index": new_index, "r_start": t["r_start"], "r_end": t["r_end"],
                        "source_sentence_id": t["source_sentence_id"], "s_start": t["s_start"], "s_end": t["s_end"]})
    return [], {"sentences": sentences, "terms": carried + res.terms, "annotations": res.annotations,
                "unplaced": res.unplaced, "replaced": n_new}


def carried_annotations(db, sr, n_new: int) -> list[dict[str, Any]]:
    """The old version's annotations on the sentences that stay, at their new positions."""
    old = sr.version["sentences"]
    position = {s["id"]: i for i, s in enumerate(old)}
    out = []
    for a in quality_repo.annotations(db, sr.version["id"]):
        rid = a.pop("rendered_sentence_id")
        if rid is not None:
            i = position[rid]
            if i == sr.target_index:
                continue
            a["sentence_index"] = i if i < sr.target_index else i + n_new - 1
        out.append(a)
    return out


def _fails_in_new(state, uc: UnitContext, chunk_id: str, sr, spliced: dict[str, Any],
                  quality: dict[str, Any]) -> bool:
    """Whether a failure comes from the replacement sentences; only then is a sentence retried."""
    covered = set(sr.version["sentences"][sr.target_index]["covers"]) | {None}
    for key in ("missing_glosses", "violations", "unreported_reading"):
        if any(item.get("source_sentence_id") in covered for item in quality[key]):
            return True
    if "too_close" in quality["flags"]:
        new = spliced["sentences"][sr.target_index:sr.target_index + spliced["replaced"]]
        block = uc.block(uc.chunk(chunk_id)["block_id"])
        share = overlap.measure(" ".join(s["text"] for s in new), uc.block_text(block), uc.chunk_text(chunk_id))
        return share["overlap"] is not None and share["overlap"] > quality["overlap_threshold"]
    return False


async def regenerate_sentence(state, chunk_id: str, rendered_sentence_id: str, *, emit: Emit,
                              preset: str | None = None, hint: str | None = None,
                              purpose: str | None = None) -> BatchResult:
    from philreader.render.prompts import build_sentence_request

    db = state.db
    profile = state.profile()
    chunk = chunks_repo.get_chunk(db, chunk_id)
    uc = UnitContext.load(db, chunk["reading_unit_id"])
    result = BatchResult()
    version = renderings_repo.version_detail(db, chunk["shown_version_id"]) if chunk["shown_version_id"] else None
    if version is None or not any(s["id"] == rendered_sentence_id for s in version["sentences"]):
        raise KeyError(rendered_sentence_id)
    model = state.resolver().current()
    preread = (renderings_repo.latest_preread(db, uc.unit["id"], status="ready")
               or renderings_repo.latest_preread(db, uc.unit["id"]))
    glossary = _glossary_for(state, uc, [chunk_id])

    def fail(reason: str) -> BatchResult:
        chunks_repo.set_status(db, chunk_id, "failed", reason)
        emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "failed", "reason": reason})
        result.failed[chunk_id] = reason
        return result

    if model is None:
        return fail("No model has been resolved yet; connect to the internet and try again.")
    chunks_repo.set_status(db, chunk_id, "pending")
    emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "pending", "reason": None})

    async def on_text(delta: str, seen={"first": False}) -> None:  # noqa: B006 - per-call closure state
        if not seen["first"]:
            seen["first"] = True
            chunks_repo.set_status(db, chunk_id, "streaming")
            emit({"type": "chunk_status", "chunk_id": chunk_id, "status": "streaming", "reason": None})

    async def attempt(sr):
        def validate(data):
            return validate_sentence_output(sr, data)[0]
        try:
            out = await execute(db, state.client, sr.request, pricing=state.pricing, on_text=on_text,
                                validate=validate)
            result.cost_usd += out.cost_usd
            return [], validate_sentence_output(sr, out.data)[1], out.call_id, out.data
        except InvalidOutput as inv:
            result.cost_usd += inv.cost_usd
            return inv.errors, None, inv.call_id, inv.data

    request_info = {"kind": "sentence", "sentence_id": rendered_sentence_id}
    for k, v in (("preset", preset), ("hint", hint)):
        if v not in (None, ""):
            request_info[k] = v
    try:
        sr = build_sentence_request(profile, model, uc, chunk_id, preread, glossary, version, rendered_sentence_id,
                                    preset=preset, hint=hint, purpose=purpose)
        errors, spliced, call_id, data = await attempt(sr)
        if errors:
            rep = build_sentence_request(profile, model, uc, chunk_id, preread, glossary, version,
                                         rendered_sentence_id, preset=preset, hint=hint, repair=(data, errors))
            errors, spliced, call_id, _ = await attempt(rep)
            request_info["repaired"] = True
        if errors:
            return fail(failure_reason(errors))
    except ModelError as err:
        return fail(err.message)

    checker = Checker(state, uc)
    instructions = None  # a sentence request does not use the paragraph instructions

    def store_version(sr_, spliced_, call_id_, info, based_on) -> tuple[str, dict[str, Any]]:
        annotations = carried_annotations(db, sr_, spliced_["replaced"]) + spliced_["annotations"]
        v = renderings_repo.insert_rendering_version(
            db, chunk_id=chunk_id, author="ai", request=info, sentences=spliced_["sentences"],
            preread_version_id=(preread or {}).get("id"), provenance_call_id=call_id_, terms=spliced_["terms"],
            based_on_version_id=based_on, source_text_sha256=uc.chunk_text_sha(chunk_id), annotations=annotations,
            # Notes and the role describe the source, which did not change (specs/004 research R4).
            role_in_paragraph=sr_.version["role_in_paragraph"], notes=sr_.version["notes"])
        quality = checker.check(chunk_id, sentences=spliced_["sentences"],
                                attached={t["entry_id"] for t in spliced_["terms"]}, annotations=annotations,
                                unplaced=spliced_["unplaced"], instructions_version=instructions)
        return v["id"], quality

    first_id, quality = store_version(sr, spliced, call_id, request_info, version["id"])
    shown_id = first_id
    if quality["flags"] and _fails_in_new(state, uc, chunk_id, sr, spliced, quality):
        retry = build_sentence_request(profile, model, uc, chunk_id, preread, glossary, version,
                                       rendered_sentence_id, preset=preset, hint=hint,
                                       feedback=(data, _problems(uc, [(chunk_id, quality)])))
        try:
            errors, respliced, retry_call, _ = await attempt(retry)
        except ModelError:
            quality = {**quality, "flags": quality["flags"] + ["unverified"]}
        else:
            quality = {**quality, "retried": True}
            if not errors:
                checker.store(first_id, quality)
                shown_id, quality = store_version(retry, respliced, retry_call,
                                                  {**request_info, "kind": "quality_retry"}, first_id)
    checker.store(shown_id, quality)
    _publish(state, uc, chunk_id, shown_id, emit)
    result.ready.append(chunk_id)
    return result
