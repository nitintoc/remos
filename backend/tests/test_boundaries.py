"""Module boundaries (section 4.2), checked by reading the source code.

- Modules use each other's public package (`from app.assets import ...`), never
  another module's internals. `core` is shared and may be used by everyone.
- Modules do not touch tables owned by another module.
- Only `gate` may call a connector's write functions (rule 1).
- The context manager has no code path to wages (rule 9).
- Only `ai` talks to AI providers.
"""

import ast
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"
MODULES = sorted(p.name for p in APP.iterdir() if p.is_dir() and (p / "__init__.py").exists())

TABLE_OWNERS = {
    "core": ["organizations", "users", "memberships", "sessions", "actors", "active_versions"],
    "assets": ["assets", "files", "wages", "wage_views", "suggestions"],
    "workflows": ["workflows", "runs", "run_steps"],
    "agents": ["agents"],
    "tools": ["tools", "tool_tests"],
    "gate": ["actions", "action_events", "approvals", "approval_answers", "approval_rules"],
    "record": ["decisions", "links", "outcomes"],
    "ai": ["ai_settings", "ai_calls"],
    "connectors": ["connections"],
}
SQL_USE = r"\b(?:from|into|update|join|table)\s+\"?{table}\"?\b"
AI_SDKS = {"anthropic", "openai", "mistralai"}


def _files(module: str) -> list[Path]:
    return sorted((APP / module).rglob("*.py"))


def _imports(path: Path) -> list[tuple[str, list[str]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[str, list[str]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.append((node.module, [a.name for a in node.names]))
        elif isinstance(node, ast.Import):
            found.extend((a.name, []) for a in node.names)
    return found


def _strings(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def test_ownership_map_covers_every_table() -> None:
    sql = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted((APP.parent / "migrations" / "sql").glob("*.sql"))
    )
    tables = set(re.findall(r"^create table (\w+)", sql, flags=re.MULTILINE))
    owned = {t for ts in TABLE_OWNERS.values() for t in ts}
    assert tables == owned


@pytest.mark.parametrize("module", MODULES)
def test_only_public_packages_of_other_modules(module: str) -> None:
    bad = []
    for path in _files(module):
        for name, _ in _imports(path):
            parts = name.split(".")
            if parts[0] != "app" or len(parts) < 3:
                continue
            other = parts[1]
            if other not in (module, "core"):
                bad.append(f"{path.relative_to(APP)} imports {name}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("module", MODULES)
def test_no_other_modules_tables(module: str) -> None:
    bad = []
    foreign = [t for owner, ts in TABLE_OWNERS.items() if owner != module for t in ts]
    for path in _files(module):
        for s in _strings(path):
            for table in foreign:
                if re.search(SQL_USE.format(table=table), s, flags=re.IGNORECASE):
                    bad.append(f"{path.relative_to(APP)} uses table {table}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("module", [m for m in MODULES if m not in ("gate", "connectors")])
def test_only_gate_calls_connector_writes(module: str) -> None:
    bad = []
    for path in _files(module):
        for name, names in _imports(path):
            if name.startswith("app.connectors") or name == "app" and "connectors" in names:
                bad.append(f"{path.relative_to(APP)} imports {name}")
        if re.search(r"\.perform\s*\(", path.read_text(encoding="utf-8")):
            bad.append(f"{path.relative_to(APP)} calls perform()")
    assert not bad, "\n".join(bad)


def test_context_manager_never_reaches_wages() -> None:
    for path in _files("context"):
        assert "wage" not in path.read_text(encoding="utf-8").lower(), path


@pytest.mark.parametrize("module", [m for m in MODULES if m != "ai"])
def test_only_ai_module_talks_to_providers(module: str) -> None:
    for path in _files(module):
        for name, _ in _imports(path):
            assert name.split(".")[0] not in AI_SDKS, f"{path} imports {name}"
