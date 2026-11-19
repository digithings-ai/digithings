"""The no-order wall (plan §9.8).

`trading/` and `investing/` may read research, portfolio sizing/risk, indicators,
strategies, stats, charts and the backtest runner. They may not import the broker
or execution paths, live Nautilus clients, the LuxAlgo mirror or strategy-runner
code. Modelled on `data/luxalgo/license_guard.scan_source_code_references`.

The last test plants a forbidden import and proves the scan reports it, so a green
run cannot be a matcher that never matches.

**Limits, on purpose.** This is a guard, not a sandbox. It reads import statements
from the AST only: `importlib.import_module("digiquant.brokers")`, `__import__`, a
string-built module name, or a local helper called `strategy_runner` that itself
imports nothing are not caught, and a file that fails to parse is skipped. The
broker and execution trees, their RLS and their review remain the real boundary;
this test exists so a direct import cannot land unnoticed.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("digiquant/src/digiquant/trading", "digiquant/src/digiquant/investing")

FORBIDDEN_PREFIXES = (
    "digiquant.brokers",
    "digiquant.execution",
    "digiquant.data.luxalgo",
    "nautilus_trader.execution",
    "nautilus_trader.adapters",
)
FORBIDDEN_SUBSTRINGS = ("strategy_runner", "_mirror")


def _imports(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            yield node.lineno, (node.module or "")


def scan_forbidden_imports(root: Path) -> list[str]:
    """Return '<relpath>:<lineno> <module>' for every forbidden import under *root*."""
    hits: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        for lineno, module in _imports(tree):
            if not module:
                continue
            if module.startswith(FORBIDDEN_PREFIXES) or any(
                s in module for s in FORBIDDEN_SUBSTRINGS
            ):
                try:
                    rel = path.relative_to(root).as_posix()
                except ValueError:
                    rel = path.name
                hits.append(f"{rel}:{lineno} {module}")
    return hits


def test_the_trading_tree_cannot_reach_orders() -> None:
    trading_root = REPO_ROOT / SCANNED[0]
    assert trading_root.exists(), f"{SCANNED[0]} is missing, so this scan would prove nothing"
    hits = []
    for rel in SCANNED:
        root = REPO_ROOT / rel
        if root.exists():
            hits.extend(scan_forbidden_imports(root))
    assert hits == [], "forbidden import in the trading/investing tree: " + "; ".join(hits)


def test_the_scan_catches_a_planted_import(tmp_path) -> None:
    (tmp_path / "planted.py").write_text(
        "from digiquant.brokers import BrokerClient\n", encoding="utf-8"
    )
    hits = scan_forbidden_imports(tmp_path)
    assert len(hits) == 1
    assert "digiquant.brokers" in hits[0]


def test_the_scan_catches_a_live_nautilus_execution_client(tmp_path) -> None:
    (tmp_path / "planted.py").write_text(
        "import nautilus_trader.execution.client as c\n", encoding="utf-8"
    )
    assert scan_forbidden_imports(tmp_path)


def test_the_scan_ignores_an_allowed_import(tmp_path) -> None:
    (tmp_path / "ok.py").write_text(
        "from digiquant.portfolio.sizing import size_position\nimport polars\n", encoding="utf-8"
    )
    assert scan_forbidden_imports(tmp_path) == []
