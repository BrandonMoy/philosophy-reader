"""Repair cost estimate (research R6): local, with a range, counting groups already in the call cache."""

from __future__ import annotations

from typing import Any

from philreader.db.repo import documents as docs_repo
from philreader.render import cost as cost_mod
from philreader.render.cache import lookup, request_hash
from philreader.repair.groups import Group, build_groups, document_blocks
from philreader.repair.request import build_repair_request, repair_settings

OUTPUT_SHARE = 0.20            # proposals are short: about this share of the group's tokens, plus allowance
THINKING_ALLOWANCE = cost_mod.THINKING_ALLOWANCE


class RepairBlocked(Exception):
    def __init__(self, code: str, message: str):
        self.code, self.message = code, message
        super().__init__(message)


def repair_resolver(state):
    """Resolver for the repair model family (the profile's own resolver when the families agree)."""
    from philreader.render.models import ModelResolver
    from philreader.render.profiles import ModelSettings

    profile = state.profile()
    cfg = repair_settings(profile)
    if cfg["family"] == profile.model.family and not profile.model.pin and not cfg.get("pin"):
        return state.resolver()
    key = f"repair:{cfg['family']}:{cfg.get('pin', '')}"
    if key not in state.resolvers:
        state.resolvers[key] = ModelResolver(state.db, state.client, ModelSettings(family=cfg["family"], pin=cfg.get("pin", "")),
                                             key=f"resolved_model:{cfg['family']}")
    return state.resolvers[key]


def repair_model(state) -> str:
    cfg = repair_settings(state.profile())
    if cfg.get("pin"):
        return cfg["pin"]
    return repair_resolver(state).current() or cfg["family"]


def glossary_terms_for(state, document_id: str) -> list[str]:
    from philreader.ingest.quality import glossary_terms

    return glossary_terms(state.db, document_id)


def protected_set(state, document_id: str) -> set[str]:
    from philreader.ingest.quality import is_known, page_texts, recurring_tokens

    _, pages = page_texts(state.db, document_id)
    terms = glossary_terms_for(state, document_id)
    glossary = recurring_tokens([], terms)
    # A recurring token is protected only when it is not an ordinary English word ("colo", "diligo").
    recurring = {w for w in recurring_tokens((p.text for p in pages), []) if not is_known(w)}
    return recurring | glossary


def plan(state, document_id: str, pages: list[int] | None, *, force: bool = False) -> tuple[list[Group], list[int], dict[str, Any]]:
    """``force`` skips the verdict gate; only the evaluation uses it (its cases are repaired whatever the score)."""
    from philreader.ingest.quality import ensure_quality_report

    if force:
        blocks = document_blocks(state.db, document_id)
        chosen = sorted(set(pages) if pages else {p for b in blocks for p in b["pages"]})
        cfg = repair_settings(state.profile())
        return build_groups(blocks, set(chosen), max_words=int(cfg["group_words"])), chosen, {"blocks": blocks}
    report = ensure_quality_report(state.db, document_id)
    if report is None or report["verdict"] == "clean":
        raise RepairBlocked("not_damaged", "This document's text layer is clean; there is nothing to repair.")
    if report["verdict"] == "unusable":
        raise RepairBlocked("unusable", "This text layer is mostly unreadable, so repair will not be attempted.")
    damaged = [p["file_index"] for p in report["pages"] if p["verdict"] == "damaged"]
    chosen = sorted(set(pages) & set(damaged)) if pages else damaged
    if not chosen:
        raise RepairBlocked("not_damaged", "None of those pages is damaged.")
    blocks = document_blocks(state.db, document_id)
    if not blocks:
        raise RepairBlocked("chapters_required", "Confirm the chapter boundaries first; repair works on chapters.")
    cfg = repair_settings(state.profile())
    groups = build_groups(blocks, set(chosen), max_words=int(cfg["group_words"]))
    return groups, chosen, {"blocks": blocks}


def requests_for(state, document_id: str, groups: list[Group], model: str):
    doc = docs_repo.get_document(state.db, document_id)
    profile = state.profile()
    protected = protected_set(state, document_id)
    terms = glossary_terms_for(state, document_id)
    return [build_repair_request(profile, model, g, title=doc["title"], protected=protected, glossary_terms=terms)
            for g in groups]


def repair_estimate(state, document_id: str, pages: list[int] | None, *, force: bool = False) -> dict[str, Any]:
    groups, chosen, _ = plan(state, document_id, pages, force=force)
    model = repair_model(state)
    cfg = repair_settings(state.profile())
    reqs = requests_for(state, document_id, groups, model)
    ratio = cost_mod.token_ratio(state.db)
    price = cost_mod.price_for(state.pricing, model)
    cached = 0
    total = 0.0
    for req in reqs:
        if lookup(state.db, request_hash(req)) is not None:
            cached += 1
            continue
        in_chars = cost_mod.request_chars(req)
        out_tokens = in_chars / ratio * OUTPUT_SHARE + THINKING_ALLOWANCE.get(cfg["effort"], 600)
        total += (in_chars / ratio) * price["input"] + out_tokens * price["output"]
    mid = total / 1_000_000
    return {"groups_total": len(groups), "groups_cached": cached, "pages": chosen, "model": model,
            "est_usd_low": round(mid * (1 - cost_mod.RANGE), 6) if mid else 0,
            "est_usd_mid": mid, "est_usd_high": round(mid * (1 + cost_mod.RANGE), 6) if mid else 0}
