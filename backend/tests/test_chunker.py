from repopilot.ingestion.chunker import (
    MAX_CHUNK_LINES,
    build_search_text,
    chunk_file,
    split_identifier,
)
from repopilot.ingestion.languages import detect_language, looks_binary, should_index


def test_python_chunks_follow_definitions_and_keep_decorators() -> None:
    source = (
        "import os\n\n\n@cache\ndef load(path):\n    return path\n\n\nclass Store:\n    x = 1\n"
    )
    chunks = chunk_file(source, "python")
    by_symbol = {c.symbol: c for c in chunks}
    assert by_symbol["load"].start_line == 4  # decorator line included
    assert by_symbol["load"].content.startswith("@cache")
    assert by_symbol["Store"].kind == "class"
    module = [c for c in chunks if c.kind == "module"]
    assert module and "import os" in module[0].content


def test_large_python_class_is_split_into_methods() -> None:
    body = "\n".join(f"        value_{i} = {i}" for i in range(MAX_CHUNK_LINES))
    source = f"class Big:\n    '''doc'''\n\n    def first(self):\n{body}\n\n    def second(self):\n        return 2\n"
    chunks = chunk_file(source, "python")
    symbols = [c.symbol for c in chunks]
    assert "Big" in symbols
    assert "Big.second" in symbols
    assert all(c.end_line - c.start_line + 1 <= MAX_CHUNK_LINES + 1 for c in chunks)


def test_invalid_python_falls_back_to_windows() -> None:
    chunks = chunk_file("def broken(:\n    pass\n", "python")
    assert len(chunks) == 1 and chunks[0].kind == "window"


def test_typescript_declarations_become_chunks() -> None:
    source = (
        "import x from 'y';\n\nexport function alpha() {\n  return 1;\n}\n\nexport class Beta {}\n"
    )
    chunks = chunk_file(source, "typescript")
    assert [c.symbol for c in chunks if c.kind == "declaration"] == ["alpha", "Beta"]
    assert chunks[0].kind == "module"


def test_unknown_language_uses_overlapping_windows() -> None:
    source = "\n".join(f"line {i}" for i in range(200))
    chunks = chunk_file(source, None)
    assert len(chunks) == 3
    assert chunks[1].start_line == chunks[0].end_line - 9  # 10-line overlap


def test_identifier_splitting_and_search_text() -> None:
    assert split_identifier("getUserName") == ["get", "user", "name"]
    assert split_identifier("HTTPServer_config") == ["http", "server", "config"]
    text = build_search_text("src/user_service.py", "loadUser", "def loadUser(): parseHTTPHeader()")
    for term in ("user", "service", "load", "parse", "header"):
        assert term in text.lower()


def test_language_detection_and_filters() -> None:
    assert detect_language("a/b/main.go") == "go"
    assert detect_language("Dockerfile") == "docker"
    assert should_index("src/app.tsx")
    assert not should_index("node_modules/pkg/index.js")
    assert not should_index("package-lock.json")
    assert not should_index("dist/app.min.js")
    assert not should_index("assets/logo.png")
    assert looks_binary(b"abc\x00def") and not looks_binary(b"plain text")
