"""Deterministic chunking (FR-005, research R5) and short-chunk batching."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ChunkingConfig:
    split_over_words: int = 250
    group_min_sentences: int = 2
    group_max_sentences: int = 4
    group_target_words: tuple[int, int] = (90, 180)
    batch_short_under_words: int = 40
    batch_max_chunks: int = 5
    batch_max_total_words: int = 300

    @classmethod
    def from_profile(cls, table: dict[str, Any]) -> "ChunkingConfig":
        kw = dict(table)
        if "group_target_words" in kw:
            kw["group_target_words"] = tuple(kw["group_target_words"])
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in kw.items() if k in known})


@dataclass(frozen=True)
class ChunkPlan:
    first: int  # sentence seq (0-based, inclusive)
    last: int   # sentence seq (inclusive)
    part_of_split: bool


def word_count(text: str) -> int:
    return len(text.split())


def chunk_block(text: str, spans: list[tuple[int, int]], cfg: ChunkingConfig) -> list[ChunkPlan]:
    """Split a block into chunks of contiguous sentences.

    A block of ``split_over_words`` words or fewer is one chunk. Longer blocks are split greedily
    at sentence boundaries into groups of 2-4 sentences targeting 90-180 words; a trailing
    single-sentence group is merged backward.
    """
    n = len(spans)
    if n == 0:
        return []
    if word_count(text) <= cfg.split_over_words or n == 1:
        return [ChunkPlan(0, n - 1, False)]

    words = [word_count(text[s:e]) for s, e in spans]
    tmin, tmax = cfg.group_target_words
    groups: list[list[int]] = []
    cur: list[int] = []
    cur_words = 0
    for i in range(n):
        cur.append(i)
        cur_words += words[i]
        last = i == n - 1
        close = False
        if len(cur) >= cfg.group_max_sentences:
            close = True
        elif len(cur) >= cfg.group_min_sentences and cur_words >= tmin:
            if last or cur_words + words[i + 1] > tmax:
                close = True
        if close or last:
            groups.append(cur)
            cur, cur_words = [], 0
    if len(groups) > 1 and len(groups[-1]) == 1:
        groups[-2].extend(groups.pop())
    if len(groups) == 1:
        return [ChunkPlan(0, n - 1, True)]
    return [ChunkPlan(g[0], g[-1], True) for g in groups]


def plan_batches(chunk_words: list[int], cfg: ChunkingConfig) -> list[list[int]]:
    """Group neighbouring short chunks into one request (they stay separate chunks and rows)."""
    batches: list[list[int]] = []
    cur: list[int] = []
    total = 0
    for i, w in enumerate(chunk_words):
        if w < cfg.batch_short_under_words:
            if cur and (len(cur) >= cfg.batch_max_chunks or total + w >= cfg.batch_max_total_words):
                batches.append(cur)
                cur, total = [], 0
            cur.append(i)
            total += w
        else:
            if cur:
                batches.append(cur)
                cur, total = [], 0
            batches.append([i])
    if cur:
        batches.append(cur)
    return batches
