"""The service must not depend on server/ or client/ (plan section 1, A9)."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = {"server", "client"}


def forbidden_imports(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] in FORBIDDEN]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] in FORBIDDEN:
                found.append(node.module)
    return found


def service_files():
    for path in ROOT.rglob("*.py"):
        parts = path.relative_to(ROOT).parts
        if parts[0] in ("tests", ".venv"):
            continue
        yield path


@pytest.mark.parametrize(
    "source", ["import server", "import client.x", "from server.db import y", "from client import z"]
)
def test_guard_spots_an_import_of_server_or_client(source):
    assert forbidden_imports(source)


@pytest.mark.parametrize(
    "source", ["import json", "from connector_service.core import errors", "from . import server"]
)
def test_guard_ignores_other_imports(source):
    assert forbidden_imports(source) == []


def test_no_service_module_imports_server_or_client():
    files = list(service_files())
    assert len(files) > 40  # the scan is really looking at the service
    bad = {str(p.relative_to(ROOT)): forbidden_imports(p.read_text(encoding="utf-8")) for p in files}
    assert {k: v for k, v in bad.items() if v} == {}
