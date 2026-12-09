"""Coalesced output delta streaming for SSE delivery without per-token DB write amplification."""

from __future__ import annotations

from time import monotonic
from typing import Any, Callable


class DeltaCoalescer:
    """Coalesce small model output deltas into bounded chunks before emitting contract events."""

    def __init__(
        self,
        emit_fn: Callable[[str, int, bool], None],
        *,
        chunk_chars: int = 120,
        flush_interval_ms: int = 150,
        max_chunk_chars: int = 4096,
    ) -> None:
        self._emit_fn = emit_fn
        self._chunk_chars = max(1, min(int(chunk_chars), max_chunk_chars))
        self._flush_interval_s = max(0.0, float(flush_interval_ms) / 1000.0)
        self._max_chunk_chars = max(1, min(int(max_chunk_chars), 4096))
        self._buffer: list[str] = []
        self._buffered_len = 0
        self._chunk_index = 0
        self._last_flush = monotonic()

    @property
    def chunks_emitted(self) -> int:
        return self._chunk_index

    def push(self, piece: str) -> None:
        if not piece:
            return
        self._buffer.append(piece)
        self._buffered_len += len(piece)
        now = monotonic()
        # Keep a non-empty tail until flush(is_final=True) so the final emitted
        # contract event always carries is_final=True with minLength >= 1.
        if self._buffered_len > self._chunk_chars:
            self._drain_keep_tail()
        elif self._buffered_len > 1 and (now - self._last_flush) >= self._flush_interval_s:
            self._drain_keep_tail(min_tail=1)

    def flush(self, *, is_final: bool = True) -> None:
        if self._buffered_len > 0:
            self._drain_all(is_final=is_final)

    def _drain_keep_tail(self, *, min_tail: int | None = None) -> None:
        combined = "".join(self._buffer)
        keep = min_tail if min_tail is not None else 1
        emit_len = len(combined) - keep
        if emit_len <= 0:
            return
        to_emit = combined[:emit_len]
        tail = combined[emit_len:]
        self._buffer = [tail]
        self._buffered_len = len(tail)
        step = self._max_chunk_chars
        for i in range(0, len(to_emit), step):
            self._emit_fn(to_emit[i : i + step], self._chunk_index, False)
            self._chunk_index += 1
        self._last_flush = monotonic()

    def _drain_all(self, *, is_final: bool) -> None:
        combined = "".join(self._buffer)
        self._buffer.clear()
        self._buffered_len = 0
        if not combined:
            return
        step = self._max_chunk_chars
        slices = [combined[i : i + step] for i in range(0, len(combined), step)]
        for idx, chunk in enumerate(slices):
            final_flag = is_final and (idx == len(slices) - 1)
            self._emit_fn(chunk, self._chunk_index, final_flag)
            self._chunk_index += 1
        self._last_flush = monotonic()


def format_report_stream_markdown(report: dict[str, Any]) -> str:
    """Format a verified report into clean Markdown for progressive output delta streaming."""
    if isinstance(report.get("markdown"), str) and report["markdown"].strip():
        return report["markdown"].strip()
    sections: list[str] = []
    for issue in report.get("issues") or []:
        if not isinstance(issue, dict):
            continue
        title = str(issue.get("title") or "分析条目").strip()
        recommendation = str(issue.get("recommendation") or "").strip()
        evidence = [str(item) for item in (issue.get("evidence") or []) if item]
        lines = [f"## {title}"]
        if recommendation:
            lines.append("")
            lines.append(recommendation)
        if evidence:
            lines.append("")
            lines.append("依据：" + ", ".join(evidence))
        sections.append("\n".join(lines))
    limitations = [str(item).strip() for item in (report.get("limitations") or []) if item]
    if limitations:
        sections.append("## 限制与说明\n\n" + "\n".join(f"- {item}" for item in limitations))
    if not sections:
        msg = str(report.get("message") or "").strip()
        if msg:
            return msg
        return f"分析结束，业务结果：{report.get('outcome', 'unknown')}。"
    return "\n\n".join(sections)


def stream_text_chunks(
    text: str,
    coalescer: DeltaCoalescer,
    *,
    piece_size: int = 80,
) -> int:
    """Push text progressively through a DeltaCoalescer and finalize the stream."""
    if not text:
        return 0
    step = max(1, int(piece_size))
    for offset in range(0, len(text), step):
        coalescer.push(text[offset : offset + step])
    coalescer.flush(is_final=True)
    return coalescer.chunks_emitted


async def stream_model_deltas(
    model: Any,
    messages: list[Any],
    coalescer: DeltaCoalescer,
    **kwargs: Any,
) -> str:
    """Consume an async streaming model call, forwarding coalesced text deltas live."""
    parts: list[str] = []
    async for chunk in model.ainvoke_stream(messages, **kwargs):
        piece = getattr(chunk, "content", None)
        if isinstance(piece, str) and piece:
            parts.append(piece)
            coalescer.push(piece)
    coalescer.flush(is_final=True)
    return "".join(parts)
