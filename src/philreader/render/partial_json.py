"""Best-effort parsing of an incomplete JSON document (for streaming display and early hand-off).

The result is only used for display (partial sentences shown as "not yet checked") and to
detect that the pre-read's outline and glossary are complete. Validation always runs on the
final, complete output.
"""

from __future__ import annotations

import json
from typing import Any


def _scan(text: str) -> tuple[list[str], bool, bool]:
    stack: list[str] = []
    in_str = esc = False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]" and stack:
            stack.pop()
    return stack, in_str, esc


def _close(text: str) -> str | None:
    stack, in_str, esc = _scan(text)
    s = text
    if in_str:
        if esc:
            s = s[:-1]
        s += '"'
    s = s.rstrip()
    while s and s[-1] in ",:":
        s = s[:-1].rstrip()
    return s + "".join("}" if c == "{" else "]" for c in reversed(stack))


def parse_partial(text: str, max_tries: int = 40) -> Any | None:
    """Parse ``text`` as if the stream ended here; returns None when nothing usable parses."""
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    cut = len(text)
    for _ in range(max_tries):
        candidate = _close(text[:cut])
        if candidate:
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                pass
        # Back off to the previous structural boundary (drops a dangling key or literal).
        positions = [text.rfind(c, 0, cut) for c in ",{["]
        cut = max(positions)
        if cut <= 0:
            return None
        if text[cut] in "{[":
            cut += 1
    return None
