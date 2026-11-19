"""The no-order wall for the offline trading core.

`trading/` and `investing/` may read research, portfolio sizing/risk, indicators,
strategies, stats, charts and the backtest runner. They may not import the broker
or execution paths, anything that opens the network or a subprocess, a live
trading client, the LuxAlgo mirror or strategy-runner code — and the wall may not
be bypassed by an import form.

The last tests plant each bypass in a realistic package tree and prove the scan
reports it, so a green run cannot be a matcher that never matches.

**Limits, on purpose.** This is a guard, not a sandbox:

- It reads import statements from the AST only. `importlib.import_module`,
  `__import__`, a string-built module name, or a local helper named
  `strategy_runner` that itself imports nothing are not caught; a file that fails
  to parse is skipped.
- The banned network names are the ones listed below: `requests`, `httpx`,
  `aiohttp`, `socket`, `ssl`, `smtplib`, `urllib.request` and `http.client`.
  Some other route to a socket, or a network call made by an allowed module,
  would not be caught: this is a wall, not an OS sandbox.
- It is a direct-import check. A module it allows (say `digiquant.portfolio`)
  could import a broker transitively; that is not followed here.
- Attribute use is out of scope: `os.environ`, a credential read through an
  allowed module, and a raw socket built from `__import__` are not scanned.
- A banned module reached through its bare parent is not caught either: the ban
  is on `urllib.request`, so `import urllib` followed by
  `urllib.request.urlopen(...)` reads as `urllib` and passes.

The broker and execution trees, their authorisation and their review remain the
real boundary; this test exists so a direct import cannot land unnoticed.
"""

import ast
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("digiquant/src/digiquant/trading", "digiquant/src/digiquant/investing")

# Anything that places, stages, routes or prices an order; anything that opens the
# network or a subprocess; anything that carries a live trading client; and the
# modules that wrap the broker layer on our side.
FORBIDDEN_PREFIXES = (
    "digiquant.brokers",
    "digiquant.execution",
    "digiquant.service",
    "digiquant.portfolio.writers",
    "digiquant.profiles",
    "digiquant.data.luxalgo",
    "digiquant.nautilus_runner",
    "nautilus_trader.execution",
    "nautilus_trader.adapters",
    "nautilus_trader.live",
    "nautilus_trader.trading",
    "nautilus_trader.model.orders",
    "requests",
    "httpx",
    "aiohttp",
    "socket",
    "ssl",
    "smtplib",
    "urllib.request",
    "http.client",
    "subprocess",
    "digikey",
    "digivault",
    "alpaca",
    "ib_insync",
    "ccxt",
)
FORBIDDEN_SUBSTRINGS = ("strategy_runner", "_mirror")


def _package_of(path: Path, root: Path) -> str:
    """The dotted package a file lives in, from the last `digiquant` component."""
    parts = list(path.relative_to(root).with_suffix("").parts)
    if "digiquant" not in parts:
        return ""
    index = len(parts) - 1 - parts[::-1].index("digiquant")
    package = parts[index:]
    if package and package[-1] == "__init__":
        package = package[:-1]  # a package's own module path is its directory
    elif package:
        package = package[:-1]  # drop the file stem: this is the package, not the module
    return ".".join(package)


def _candidates(path: Path, root: Path, node: ast.AST) -> list[str]:
    """Every dotted module name an import statement could resolve to."""
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]

    module = node.module or ""
    level = node.level or 0
    base = ""
    if level:
        package = _package_of(path, root)
        parts = package.split(".") if package else ["digiquant"]
        # `from .x` stays in this package; `from ..x` climbs one level, and so on.
        keep = len(parts) - (level - 1)
        base = ".".join(parts[:keep]) if keep > 0 else "digiquant"

    resolved = ".".join(part for part in (base, module) if part)
    names = [resolved] if resolved else []
    for alias in node.names:
        if alias.name == "*":
            continue
        names.append(f"{resolved}.{alias.name}" if resolved else alias.name)
        # `from digiquant import brokers` is `digiquant.brokers` in everything but spelling.
        names.append(alias.name)
    return names


def scan_forbidden_imports(root: Path) -> list[str]:
    """Return '<relpath>:<lineno> <module>' for every forbidden import under *root*."""
    root = Path(root)
    hits: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for name in _candidates(path, root, node):
                if not name:
                    continue
                if name.startswith(FORBIDDEN_PREFIXES) or any(
                    s in name for s in FORBIDDEN_SUBSTRINGS
                ):
                    try:
                        rel = path.relative_to(root).as_posix()
                    except ValueError:
                        rel = path.name
                    hits.append(f"{rel}:{node.lineno} {name}")
                    break  # one hit per import statement, not one per alias
    return hits


def _plant(tmp_path: Path, body: str, *, module: str = "trading") -> Path:
    """Write a source file into a tree shaped like the real package."""
    target = tmp_path / "digiquant" / "src" / "digiquant" / module / "planted.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    return tmp_path


def test_the_trading_tree_cannot_reach_orders() -> None:
    trading_root = REPO_ROOT / SCANNED[0]
    assert trading_root.exists(), f"{SCANNED[0]} is missing, so this scan would prove nothing"
    hits = []
    for rel in SCANNED:
        root = REPO_ROOT / rel
        if root.exists():
            hits.extend(scan_forbidden_imports(root))
    assert hits == [], "forbidden import in the trading/investing tree: " + "; ".join(hits)


@pytest.mark.parametrize(
    "body",
    [
        "from digiquant.brokers import BrokerClient\n",
        "import digiquant.brokers as b\n",
        "from digiquant import brokers\n",
        "from digiquant import execution as e\n",
        "from .. import brokers\n",
        "from ..brokers import BrokerClient\n",
        "from ..brokers.alpaca import Client\n",
        "from ..execution import submit\n",
        "from digiquant.execution import submit_order\n",
        "import requests\n",
        "import subprocess\n",
        "from nautilus_trader.live import LiveRunner\n",
    ],
)
def test_each_bypass_form_is_caught(tmp_path, body: str) -> None:
    root = _plant(tmp_path, body)
    hits = scan_forbidden_imports(root)
    assert len(hits) == 1, f"{body.strip()} produced {hits}"
    assert "planted.py:1" in hits[0]


def test_the_scan_catches_a_planted_import(tmp_path) -> None:
    root = _plant(tmp_path, "from digiquant.brokers import BrokerClient\n")
    assert "digiquant.brokers" in scan_forbidden_imports(root)[0]


def test_an_allowed_import_is_not_flagged(tmp_path) -> None:
    root = _plant(
        tmp_path,
        """
        from digiquant.portfolio.sizing import size_position
        from digiquant.indicators import atr
        import polars
        import pydantic
        from .ledger import Ledger
        """,
    )
    assert scan_forbidden_imports(root) == []


@pytest.mark.parametrize(
    "body",
    [
        "import urllib.request\n",
        "from http.client import HTTPSConnection\n",
        "import ssl\n",
        "import smtplib\n",
        "from digikey import get_key\n",
        "import digivault\n",
    ],
)
def test_stdlib_network_and_credential_modules_are_caught(tmp_path, body: str) -> None:
    root = _plant(tmp_path, body)
    assert len(scan_forbidden_imports(root)) == 1, body
