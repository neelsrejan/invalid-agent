"""Keep a hosted prompt inside the free-tier input budget.

The estimate is four characters per token, rounded up. The cap is 1800
so one week call stays well under the shared 7000-token input limit.
Lowest-priority sections are dropped first. The question is shortened
only after that context is gone.
"""

from __future__ import annotations

PROMPT_TOKEN_CAP = 1800


def estimate_tokens(text: str) -> int:
    raw = str(text or "")
    if not raw:
        return 0
    return (len(raw) + 3) // 4


def prompt_tokens(system: str, user: str) -> int:
    return estimate_tokens(f"{system}\n{user}")


def fit_user(system: str, sections: list[str], question: str, *, cap: int = PROMPT_TOKEN_CAP) -> str:
    """The user message. ``sections`` are highest priority first."""
    blocks = [str(section or "").strip() for section in sections if str(section or "").strip()]
    asked = str(question or "").strip()
    while blocks and not _fits(system, blocks, asked, cap):
        trimmed = _trim_last(system, blocks, asked, cap)
        if trimmed:
            blocks[-1] = trimmed
            break
        blocks.pop()
    user = _join(blocks, asked)
    if prompt_tokens(system, user) > cap:
        kept = _join(blocks, "")
        prefix = f"{kept}\n\n" if kept else ""
        overhead = prompt_tokens(system, f"{prefix}User:\n")
        user = f"{prefix}User:\n{_cut(asked, max(0, cap - overhead))}"
    while user and prompt_tokens(system, user) > cap:
        user = user[:-1].rstrip()
    return user


def _fits(system: str, blocks: list[str], question: str, cap: int) -> bool:
    return prompt_tokens(system, _join(blocks, question)) <= cap


def _join(blocks: list[str], question: str) -> str:
    parts = [block for block in blocks if block]
    parts.append(f"User:\n{question}" if question else "User:")
    return "\n\n".join(parts)


def _trim_last(system: str, blocks: list[str], question: str, cap: int) -> str:
    if not _fits(system, blocks[:-1], question, cap):
        return ""
    piece = blocks[-1]
    best = ""
    lo = 0
    hi = len(piece)
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = piece[:mid].rstrip()
        if candidate and _fits(system, blocks[:-1] + [candidate], question, cap):
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _cut(text: str, tokens: int) -> str:
    if estimate_tokens(text) <= tokens:
        return text
    clipped = text[: max(0, tokens * 4)]
    if "\n" in clipped:
        clipped = clipped.rsplit("\n", 1)[0]
    return clipped.rstrip()
