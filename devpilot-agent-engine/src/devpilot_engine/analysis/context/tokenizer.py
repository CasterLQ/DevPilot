"""Accurate token counting and token-budgeted excerpting for context engineering."""

from __future__ import annotations

import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

_WORD_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\sA-Za-z0-9_\u4e00-\u9fff]")


@lru_cache(maxsize=1)
def _load_backend() -> tuple[str, Any]:
    """Select the most accurate locally available tokenizer without network downloads."""
    try:
        import tiktoken  # type: ignore[import-not-found]

        return ("tiktoken:cl100k_base", tiktoken.get_encoding("cl100k_base"))
    except Exception:
        pass

    # Reuse a cached HuggingFace tokenizer.json from FastEmbed/HF cache if available.
    search_roots = [
        os.getenv("FASTEMBED_CACHE_PATH", ""),
        os.getenv("HF_HOME", ""),
        "/models",
    ]
    try:
        from tokenizers import Tokenizer

        for root in search_roots:
            if not root:
                continue
            path = Path(root)
            if not path.is_dir():
                continue
            for candidate in sorted(path.rglob("tokenizer.json")):
                try:
                    return (f"hf_tokenizer:{candidate.parent.name}", Tokenizer.from_file(str(candidate)))
                except Exception:
                    continue
    except Exception:
        pass

    return ("cjk_aware_subword_estimator", None)


def tokenizer_backend() -> str:
    return _load_backend()[0]


def count_text_tokens(text: str) -> int:
    if not text:
        return 0
    name, backend = _load_backend()
    if name.startswith("tiktoken:") and backend is not None:
        return len(backend.encode(text, disallowed_special=()))
    if name.startswith("hf_tokenizer:") and backend is not None:
        return len(backend.encode(text, add_special_tokens=False).ids)

    # CJK-aware subword estimation: ASCII words (~1 token per 4 chars), CJK ~1.4 tokens/char, punctuation ~1 token.
    total = 0.0
    for token in _WORD_RE.findall(text):
        ch = token[0]
        if "\u4e00" <= ch <= "\u9fff":
            total += 1.4
        elif ch.isalnum() or ch == "_":
            total += max(1.0, math.ceil(len(token) / 4.0))
        else:
            total += 1.0
    return max(1, int(math.ceil(total)))


def count_json_tokens(value: Any) -> int:
    if isinstance(value, str):
        return count_text_tokens(value)
    serialized = json.dumps(value, ensure_ascii=False, default=str)
    return count_text_tokens(serialized)


def excerpt_to_token_budget(content: str, max_tokens: int, query: str | None = None) -> str:
    """Trim content to fit within max_tokens while preserving query-matched lines and boundaries."""
    if max_tokens <= 0 or not content:
        return ""
    if count_text_tokens(content) <= max_tokens:
        return content

    lines = content.splitlines(keepends=True)
    if not lines:
        return content[: max(1, max_tokens * 2)]

    anchor_line = 0
    if query and query.strip():
        terms = [
            t
            for t in re.findall(r"[a-zA-Z0-9_]{2,}|[\u4e00-\u9fff]{2,}", query.casefold())
        ]
        for idx, line in enumerate(lines):
            lowered = line.casefold()
            if any(term in lowered for term in terms):
                anchor_line = idx
                break

    # Expand outward around the matched line so surrounding context & headings are preserved.
    selected_indices: list[int] = [anchor_line]
    left = anchor_line - 1
    right = anchor_line + 1

    # Always try to preserve a leading heading if the document starts with one.
    header_line = 0 if lines[0].lstrip().startswith("#") and anchor_line > 0 else None

    def render(indices: list[int]) -> str:
        ordered = sorted(set(indices))
        parts: list[str] = []
        prev = None
        for idx in ordered:
            if prev is not None and idx > prev + 1:
                parts.append("\n...\n")
            parts.append(lines[idx])
            prev = idx
        return "".join(parts)

    if header_line is not None and count_text_tokens(render([header_line, anchor_line])) <= max_tokens:
        selected_indices.append(header_line)

    # If the single anchor line itself exceeds budget, binary-search character length.
    if count_text_tokens(render(selected_indices)) > max_tokens:
        text = lines[anchor_line]
        lo, hi = 1, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if count_text_tokens(text[:mid]) <= max_tokens:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo]

    while left >= 0 or right < len(lines):
        grew = False
        if right < len(lines):
            trial = selected_indices + [right]
            if count_text_tokens(render(trial)) <= max_tokens:
                selected_indices = trial
                right += 1
                grew = True
            else:
                right = len(lines)
        if left >= 0:
            trial = selected_indices + [left]
            if count_text_tokens(render(trial)) <= max_tokens:
                selected_indices = trial
                left -= 1
                grew = True
            else:
                left = -1
        if not grew:
            break

    return render(selected_indices)
