"""Build the repair request for one group (research R6). Deterministic: identical groups give identical
requests, so the content-addressed cache serves repeats at no cost."""

from __future__ import annotations

from philreader.db.connection import sha256_nfc
from philreader.render.client import ModelRequest
from philreader.render.prompts import _base, model_params
from philreader.render.profiles import Profile
from philreader.repair.groups import Group

MAX_PROTECTED_LISTED = 80


def repair_settings(profile: Profile) -> dict:
    cfg = dict(profile.data.get("repair", {}))
    cfg.setdefault("family", profile.model.family)
    cfg.setdefault("effort", "low")
    cfg.setdefault("max_tokens", 16000)
    cfg.setdefault("fallbacks", profile.model.fallbacks)
    cfg.setdefault("group_words", 1500)
    return cfg


def group_text(group: Group) -> str:
    lines: list[str] = []
    for b in group.blocks:
        lines.append(f"[p{group.block_seq[b.block_id] + 1}]")
        for s in b.sentences:
            lines.append(f"[{s.label}] {b.text[s.start:s.end]}")
        lines.append("")
    return "\n".join(lines).rstrip()


def listed_protected(group: Group, protected: set[str]) -> list[str]:
    words = {w.strip(".,;:!?()\"'“”‘’").lower() for b in group.blocks for w in b.text.split()}
    return sorted(w for w in protected if w in words)[:MAX_PROTECTED_LISTED]


def build_repair_request(profile: Profile, model: str, group: Group, *, title: str, protected: set[str],
                         glossary_terms: list[str]) -> ModelRequest:
    cfg = repair_settings(profile)
    terms = sorted({*glossary_terms, *listed_protected(group, protected)}, key=str.casefold)
    text = group_text(group)
    body = (f"Document: {title}\n\nProtected terms (never change these): "
            f"{', '.join(terms) if terms else '(none)'}\n\n<text>\n{text}\n</text>")
    messages = [{"role": "user", "content": [{"type": "text", "text": body}]}]
    return _base(profile, "repair", "repair", model,
                 model_params(profile, cfg["effort"], int(cfg["max_tokens"])),
                 profile.system_prompt("repair"), messages, "repair-output",
                 {"group_text": sha256_nfc(text)},
                 {"kind": "repair", "group": group.index, "pages": sorted(group.pages)})
