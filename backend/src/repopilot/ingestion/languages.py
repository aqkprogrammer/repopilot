"""File classification: language detection and files that are not worth indexing."""

from __future__ import annotations

from pathlib import PurePosixPath

LANGUAGES: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".swift": "swift",
    ".scala": "scala",
    ".sql": "sql",
    ".sh": "shell",
    ".md": "markdown",
    ".mdx": "markdown",
    ".rst": "text",
    ".txt": "text",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".html": "html",
    ".css": "css",
    ".scss": "css",
    ".vue": "vue",
    ".svelte": "svelte",
    ".proto": "protobuf",
    ".tf": "terraform",
}
SPECIAL_FILES = {"Dockerfile": "docker", "Makefile": "make", "Justfile": "make"}

SKIP_DIRS = {
    "node_modules",
    "vendor",
    "dist",
    "build",
    ".next",
    "target",
    "__pycache__",
    ".venv",
    "venv",
    ".tox",
    "coverage",
    ".git",
    ".idea",
    ".vscode",
}
SKIP_FILES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
}
SKIP_SUFFIXES = (".min.js", ".min.css", ".map", ".snap", ".lock")


def detect_language(path: str) -> str | None:
    pure = PurePosixPath(path)
    if pure.name in SPECIAL_FILES:
        return SPECIAL_FILES[pure.name]
    return LANGUAGES.get(pure.suffix.lower())


def should_index(path: str) -> bool:
    pure = PurePosixPath(path)
    if any(part in SKIP_DIRS for part in pure.parts[:-1]):
        return False
    if pure.name in SKIP_FILES or pure.name.endswith(SKIP_SUFFIXES):
        return False
    return detect_language(path) is not None


def looks_binary(data: bytes) -> bool:
    return b"\0" in data[:8192]
