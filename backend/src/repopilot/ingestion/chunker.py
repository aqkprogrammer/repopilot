"""Split source files into retrieval chunks aligned with code structure.

Python is chunked with the standard-library AST (functions, classes, methods). Other
languages use top-level declaration patterns. Anything else falls back to overlapping
line windows. Chunks carry 1-based inclusive line ranges.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

MAX_CHUNK_LINES = 150
WINDOW_LINES = 80
WINDOW_OVERLAP = 10


@dataclass(frozen=True, slots=True)
class Chunk:
    symbol: str | None
    kind: str
    start_line: int
    end_line: int
    content: str


_DECLARATIONS: dict[str, re.Pattern[str]] = {
    "typescript": re.compile(
        r"^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
        r"(?:function\*?|class|interface|type|enum|const|let|var)\s+([A-Za-z_$][\w$]*)"
    ),
    "go": re.compile(r"^(?:func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)|type\s+([A-Za-z_]\w*))"),
    "rust": re.compile(
        r"^(?:pub(?:\([\w:]+\))?\s+)?(?:async\s+)?(?:unsafe\s+)?"
        r"(?:fn|struct|enum|trait|impl(?:<[^>]*>)?|mod|type|const|static)\s+([A-Za-z_][\w:<>, ]*)"
    ),
    "java": re.compile(
        r"^\s{0,4}(?:(?:public|private|protected|static|final|abstract|sealed|data|open|"
        r"internal|override|suspend)\s+)*(?:class|interface|enum|record|object|fun|"
        r"[\w<>\[\], ]+\s+(?=\w+\s*\())\s*([A-Za-z_]\w*)"
    ),
    "ruby": re.compile(r"^\s{0,2}(?:def|class|module)\s+([\w.:?!]+)"),
}
_DECLARATIONS["javascript"] = _DECLARATIONS["typescript"]
_DECLARATIONS["kotlin"] = _DECLARATIONS["java"]
_DECLARATIONS["csharp"] = _DECLARATIONS["java"]
_DECLARATIONS["scala"] = _DECLARATIONS["java"]

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def chunk_file(text: str, language: str | None) -> list[Chunk]:
    lines = text.splitlines()
    if not lines:
        return []
    if language == "python":
        chunks = _python_chunks(text, lines)
        if chunks is not None:
            return chunks
    pattern = _DECLARATIONS.get(language or "")
    if pattern is not None:
        return _pattern_chunks(lines, pattern)
    return _windows(lines, 1, len(lines), symbol=None, kind="window")


def _slice(lines: list[str], start: int, end: int) -> str:
    return "\n".join(lines[start - 1 : end])


def _windows(
    lines: list[str], start: int, end: int, *, symbol: str | None, kind: str
) -> list[Chunk]:
    chunks: list[Chunk] = []
    cursor = start
    while cursor <= end:
        stop = min(cursor + WINDOW_LINES - 1, end)
        content = _slice(lines, cursor, stop)
        if content.strip():
            chunks.append(Chunk(symbol, kind, cursor, stop, content))
        if stop == end:
            break
        cursor = stop - WINDOW_OVERLAP + 1
    return chunks


def _python_chunks(text: str, lines: list[str]) -> list[Chunk] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    chunks: list[Chunk] = []
    covered: set[int] = set()

    def node_span(node: ast.AST) -> tuple[int, int]:
        decorators = getattr(node, "decorator_list", [])
        start = min([d.lineno for d in decorators] + [node.lineno])  # type: ignore[attr-defined]
        return start, node.end_lineno or node.lineno  # type: ignore[attr-defined]

    defs = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    for node in tree.body:
        if not isinstance(node, defs):
            continue
        start, end = node_span(node)
        covered.update(range(start, end + 1))
        kind = "class" if isinstance(node, ast.ClassDef) else "function"
        if end - start + 1 <= MAX_CHUNK_LINES or not isinstance(node, ast.ClassDef):
            if end - start + 1 <= MAX_CHUNK_LINES:
                chunks.append(Chunk(node.name, kind, start, end, _slice(lines, start, end)))
            else:
                chunks.extend(_windows(lines, start, end, symbol=node.name, kind=kind))
            continue
        # Large class: header up to the first method, then one chunk per method.
        methods = [child for child in node.body if isinstance(child, defs)]
        header_end = (node_span(methods[0])[0] - 1) if methods else end
        chunks.append(
            Chunk(node.name, "class", start, header_end, _slice(lines, start, header_end))
        )
        for method in methods:
            m_start, m_end = node_span(method)
            symbol = f"{node.name}.{method.name}"
            if m_end - m_start + 1 <= MAX_CHUNK_LINES:
                chunks.append(
                    Chunk(symbol, "method", m_start, m_end, _slice(lines, m_start, m_end))
                )
            else:
                chunks.extend(_windows(lines, m_start, m_end, symbol=symbol, kind="method"))

    # Module-level code not inside a top-level definition (imports, constants, scripts).
    run_start: int | None = None
    for number in range(1, len(lines) + 2):
        inside = number <= len(lines) and number not in covered
        if inside and run_start is None:
            run_start = number
        elif not inside and run_start is not None:
            chunks.extend(_windows(lines, run_start, number - 1, symbol=None, kind="module"))
            run_start = None
    return sorted(chunks, key=lambda c: c.start_line)


def _pattern_chunks(lines: list[str], pattern: re.Pattern[str]) -> list[Chunk]:
    boundaries: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        match = pattern.match(line)
        if match:
            name = next((group for group in match.groups() if group), None)
            boundaries.append((number, (name or "").strip()))
    if not boundaries:
        return _windows(lines, 1, len(lines), symbol=None, kind="window")
    chunks: list[Chunk] = []
    if boundaries[0][0] > 1:
        chunks.extend(_windows(lines, 1, boundaries[0][0] - 1, symbol=None, kind="module"))
    for index, (start, name) in enumerate(boundaries):
        end = boundaries[index + 1][0] - 1 if index + 1 < len(boundaries) else len(lines)
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 <= MAX_CHUNK_LINES:
            content = _slice(lines, start, end)
            if content.strip():
                chunks.append(Chunk(name or None, "declaration", start, end, content))
        else:
            chunks.extend(_windows(lines, start, end, symbol=name or None, kind="declaration"))
    return chunks


def split_identifier(token: str) -> list[str]:
    parts: list[str] = []
    for piece in token.split("_"):
        parts.extend(p.lower() for p in _CAMEL.split(piece) if p)
    return parts


def build_search_text(path: str, symbol: str | None, content: str, limit: int = 200_000) -> str:
    """Text fed to PostgreSQL full-text search. Adds split identifiers so a query for
    ``user name`` matches ``getUserName`` and ``user_name``."""
    identifiers = {token for token in _IDENTIFIER.findall(content)}
    expanded: set[str] = set()
    for token in identifiers:
        pieces = split_identifier(token)
        if len(pieces) > 1:
            expanded.update(pieces)
    path_terms = " ".join(re.split(r"[/._-]+", path))
    symbol_terms = " ".join(split_identifier(symbol)) if symbol else ""
    text = f"{path_terms} {symbol or ''} {symbol_terms} {content} {' '.join(sorted(expanded))}"
    return text[:limit]
