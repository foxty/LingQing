"""Sandbox stack must depend on common + infra only (not tenant capabilities)."""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]

_FORBIDDEN_PREFIXES = (
    "apps.shared.live_app",
    "apps.shared.document",
    "apps.shared.search",
    "apps.tenant_app_service",
)

_SCAN_ROOTS = (
    _REPO_ROOT / "apps" / "sandbox_service",
    _REPO_ROOT / "apps" / "shared" / "infra" / "sandbox",
)


def _python_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*.py") if p.is_file()]


def _forbidden_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: list[str] = []
    rel = path.relative_to(_REPO_ROOT).as_posix()
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        for mod in modules:
            if not mod.startswith("apps."):
                continue
            for prefix in _FORBIDDEN_PREFIXES:
                if mod.startswith(prefix):
                    hits.append(f"{rel} imports {mod}")
    return hits


def test_sandbox_packages_do_not_import_capabilities() -> None:
    violations: list[str] = []
    for root in _SCAN_ROOTS:
        if not root.exists():
            continue
        for path in _python_files(root):
            violations.extend(_forbidden_imports(path))
    assert violations == []