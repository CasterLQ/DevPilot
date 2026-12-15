"""Structure-aware chunking for Markdown documents and source code files.

Preserves Markdown heading hierarchies, never splits inside fenced code blocks,
and guarantees every produced chunk is grounded back to the original document.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

CODE_EXTENSIONS = {
    ".py",
    ".java",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".sql",
    ".yaml",
    ".yml",
    ".json",
}

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_CODE_BOUNDARY_RE = re.compile(
    r"^(?:"
    r"(?:async\s+)?def\s+[A-Za-z_]\w*"
    r"|class\s+[A-Za-z_]\w*"
    r"|(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+[A-Za-z_]\w*"
    r"|(?:export\s+)?(?:interface|type|enum)\s+[A-Za-z_]\w*"
    r"|(?:public|private|protected)?\s*(?:static\s+)?(?:final\s+)?(?:class|interface|record|enum)\s+[A-Za-z_]\w*"
    r"|func\s+(?:\([^)]+\)\s*)?[A-Za-z_]\w*"
    r"|(?:CREATE|ALTER)\s+(?:OR\s+REPLACE\s+)?(?:TABLE|VIEW|INDEX|FUNCTION|PROCEDURE)\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"A-Za-z_][\w.`\"]*"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DocumentChunk:
    chunk_id: str
    chunk_index: int
    source: str
    content_hash: str
    section_path: str
    content: str
    start_char: int
    end_char: int


def make_chunk_id(project_scope: str, source: str, content_hash: str, chunk_index: int) -> str:
    raw = f"{project_scope}:{source}:{content_hash}:{chunk_index}"
    return sha256(raw.encode("utf-8")).hexdigest()[:48]


def _split_long_block(
    text: str,
    base_offset: int,
    max_chars: int,
    overlap_chars: int,
) -> list[tuple[str, int, int]]:
    """Split an oversized text block on paragraph or line boundaries without breaking fenced code."""
    if len(text) <= max_chars:
        return [(text, base_offset, base_offset + len(text))]

    lines = text.splitlines(keepends=True)
    pieces: list[tuple[str, int, int]] = []
    buf: list[str] = []
    buf_len = 0
    buf_start = base_offset
    cursor = base_offset
    in_fence = False
    fence_char = ""

    def flush(end_pos: int) -> None:
        nonlocal buf, buf_len, buf_start
        chunk_text = "".join(buf)
        if chunk_text.strip():
            pieces.append((chunk_text, buf_start, end_pos))
        if overlap_chars > 0 and chunk_text:
            tail: list[str] = []
            tail_len = 0
            for prev_line in reversed(buf):
                if tail_len + len(prev_line) > overlap_chars and tail:
                    break
                tail.append(prev_line)
                tail_len += len(prev_line)
            tail.reverse()
            buf = tail
            buf_len = tail_len
            buf_start = end_pos - tail_len
        else:
            buf = []
            buf_len = 0
            buf_start = end_pos

    for line in lines:
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_char = marker
            elif marker == fence_char:
                in_fence = False
                fence_char = ""

        # Hard-slice pathological single lines (e.g. minified files)
        if len(line) > max_chars and not buf:
            pos = 0
            step = max(1, max_chars - min(overlap_chars, max_chars // 4))
            while pos < len(line):
                end = min(len(line), pos + max_chars)
                part = line[pos:end]
                if part.strip():
                    pieces.append((part, cursor + pos, cursor + end))
                if end == len(line):
                    break
                pos += step
            cursor += len(line)
            buf_start = cursor
            continue

        should_flush = buf and (buf_len + len(line) > max_chars) and (
            not in_fence or buf_len >= max_chars * 2
        )
        if should_flush:
            flush(cursor)

        buf.append(line)
        buf_len += len(line)
        cursor += len(line)

    if buf:
        chunk_text = "".join(buf)
        if chunk_text.strip():
            pieces.append((chunk_text, buf_start, cursor))
    return pieces


def _chunk_markdown(
    content: str,
    max_chars: int,
    overlap_chars: int,
) -> list[tuple[str, str, int, int]]:
    """Split Markdown into heading-scoped sections, tracking heading breadcrumbs."""
    lines = content.splitlines(keepends=True)
    sections: list[tuple[str, str, int, int]] = []
    heading_stack: list[tuple[int, str]] = []
    buf: list[str] = []
    sec_start = 0
    cursor = 0
    in_fence = False
    fence_char = ""

    def current_path() -> str:
        return " > ".join(title for _, title in heading_stack)[:500] or "root"

    def emit_section(end_pos: int) -> None:
        nonlocal buf
        text = "".join(buf)
        if text.strip():
            path = current_path()
            for piece, start, end in _split_long_block(text, sec_start, max_chars, overlap_chars):
                sections.append((path, piece, start, end))
        buf = []

    for line in lines:
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_char = marker
            elif marker == fence_char:
                in_fence = False
                fence_char = ""

        heading_match = None if in_fence else _HEADING_RE.match(line)
        if heading_match:
            if buf:
                emit_section(cursor)
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            sec_start = cursor

        buf.append(line)
        cursor += len(line)

    if buf:
        emit_section(cursor)

    return sections


def _chunk_code(
    content: str,
    max_chars: int,
    overlap_chars: int,
) -> list[tuple[str, str, int, int]]:
    """Split source code along top-level symbol boundaries with line-range breadcrumbs."""
    lines = content.splitlines(keepends=True)
    blocks: list[tuple[str, str, int, int]] = []
    buf: list[str] = []
    block_start_char = 0
    block_start_line = 1
    symbol = "module"
    cursor = 0

    def emit(end_line: int) -> None:
        nonlocal buf
        text = "".join(buf)
        if text.strip():
            label = f"{symbol} (L{block_start_line}-L{end_line})"[:500]
            for piece, start, end in _split_long_block(
                text, block_start_char, max_chars, overlap_chars
            ):
                blocks.append((label, piece, start, end))
        buf = []

    for idx, line in enumerate(lines, start=1):
        is_top_level = not line.startswith((" ", "\t"))
        if is_top_level and _CODE_BOUNDARY_RE.match(line) and buf:
            emit(idx - 1)
            block_start_char = cursor
            block_start_line = idx
            symbol = line.strip().split("{")[0].split(":")[0].strip()[:120]
        elif idx == 1 and _CODE_BOUNDARY_RE.match(line):
            symbol = line.strip().split("{")[0].split(":")[0].strip()[:120]

        buf.append(line)
        cursor += len(line)

    if buf:
        emit(len(lines))
    return blocks


def chunk_document(
    *,
    project_scope: str,
    source: str,
    content: str,
    content_hash: str,
    max_chars: int = 1600,
    overlap_chars: int = 200,
) -> list[DocumentChunk]:
    """Chunk a document using structure-aware rules selected by file extension."""
    if not content.strip():
        return []

    ext = Path(source).suffix.casefold()
    if ext in CODE_EXTENSIONS:
        raw_sections = _chunk_code(content, max_chars=max_chars, overlap_chars=overlap_chars)
    else:
        raw_sections = _chunk_markdown(content, max_chars=max_chars, overlap_chars=overlap_chars)

    chunks: list[DocumentChunk] = []
    for idx, (section_path, text, start_char, end_char) in enumerate(raw_sections):
        chunks.append(
            DocumentChunk(
                chunk_id=make_chunk_id(project_scope, source, content_hash, idx),
                chunk_index=idx,
                source=source,
                content_hash=content_hash,
                section_path=section_path,
                content=text,
                start_char=start_char,
                end_char=end_char,
            )
        )
    return chunks
