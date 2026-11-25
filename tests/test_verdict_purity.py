"""Rule 2: poneglyph/verdict is pure Python. No I/O, no database, no LLM, no network."""

import ast
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

VERDICT_DIR = REPO_ROOT / "poneglyph" / "verdict"
FORBIDDEN_MODULES = (
    "sqlalchemy",
    "psycopg",
    "httpx",
    "httpx2",
    "requests",
    "urllib",
    "socket",
    "subprocess",
    "os",
    "io",
    "pathlib",
    "shutil",
    "tempfile",
    "anthropic",
    "ollama",
    "poneglyph.db",
    "poneglyph.llm",
    "poneglyph.api",
    "poneglyph.config",
    "poneglyph.ingest",
    "poneglyph.match.matcher",  # reads the database; use poneglyph.match.types instead
)
FORBIDDEN_CALLS = ("open", "eval", "exec", "__import__", "input", "print")


def modules() -> list[Path]:
    return sorted(VERDICT_DIR.glob("*.py"))


def imported_names(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            names.append(node.module)
    return names


def test_verdict_package_has_modules() -> None:
    assert {p.name for p in modules()} >= {"engine.py", "tolerance.py", "types.py", "framing.py"}


@pytest.mark.parametrize("path", modules(), ids=lambda p: p.name)
def test_no_io_imports(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for name in imported_names(tree):
        for forbidden in FORBIDDEN_MODULES:
            assert name != forbidden and not name.startswith(forbidden + "."), (path.name, name)


@pytest.mark.parametrize("path", modules(), ids=lambda p: p.name)
def test_no_io_calls(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in FORBIDDEN_CALLS, (path.name, node.func.id)


def test_the_check_catches_a_planted_import(tmp_path: Path) -> None:
    planted = tmp_path / "bad.py"
    planted.write_text("from sqlalchemy import select\nimport os.path\n", encoding="utf-8")
    names = imported_names(ast.parse(planted.read_text(encoding="utf-8")))
    assert names == ["sqlalchemy", "os.path"]
