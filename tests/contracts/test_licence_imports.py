"""Licence import contract — L1 of the r3 SPLIT PLAN (MIT→commercial).

Three checks, all enforced here:

1. ``test_mit_paths_have_no_list_x_symbol_references`` — a stdlib AST sweep of
   every ``.py`` file under the MIT layers (``digigraph/src``, ``digivault/src``;
   a ``commercial/`` segment is excluded once the later leaves create it) that
   asserts **zero List X symbol references** outside a pinned per-file
   allow-list. A reference is an AST ``Name``/``Attribute``/assignment-target
   occurrence of a List X symbol (rubric r3 §3 "reference" definition) — string
   literals, comments and docstrings are not references, so
   ``os.environ.get("DIGIQUANT_URL")`` does not count while
   ``DIGIQUANT_URL = ...`` does. This is what makes the ``research.py:888``-class
   case (symbol use without an import edge) falsifiable; import-linter alone
   only sees import edges.
2. ``test_lint_imports_contracts_kept`` — shells out to ``lint-imports`` in both
   package directories and asserts exit 0, i.e. the ``forbidden`` contracts in
   ``digigraph/pyproject.toml`` / ``digivault/pyproject.toml``
   (``mit-never-imports-commercial``) are kept. Every pinned
   ``ignore_imports`` entry must match a real edge: the contracts set
   ``unmatched_ignore_imports_alerting = "error"``, so a stale or
   non-violation pin fails this test.
3. ``test_reexport_seams_are_lazy`` — L2: in a fresh interpreter, importing a
   MIT module that re-exports a commercial one (``digigraph.graph``,
   ``digigraph.vertical_orchestrator``, ``digigraph.orchestration.builtin``)
   must leave that commercial module out of ``sys.modules`` until a re-exported
   name is actually touched. The contract above only sees import *edges*; the
   PEP 562 shims keep the edge while removing the eager import, so without this
   test a shim that silently went back to eager would still be contract green.

Run::

    pytest tests/contracts/test_licence_imports.py -q
    cd digigraph && uv run lint-imports    # contract alone
    cd digivault && uv run lint-imports
"""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ("digigraph", "digivault")

# List X — digiquant product-contract symbols (rubric r3 §2). HTTP path strings
# (/v1/orchestrator_tools etc.) are string literals and therefore not
# references under the r3 definition; the env vars count only as Name /
# assignment-target occurrences, never as os.environ.get("...") string reads.
LIST_X_SYMBOLS = frozenset(
    {
        "BacktestResult",
        "strategy_params",
        "optimization_constraints",
        "min_sharpe",
        "max_drawdown_pct",
        "min_trades",
        "DigiquantModelsConfig",
        "PRODUCT_GRAPH_SPECS",
        "DIGIQUANT_URL",
        "DIGIQUANT_DATA_DIR",
        "DIGIQUANT_OPTIMIZE_METHOD",
        "DIGIQUANT_OPTIMIZE_N_TRIALS",
        "digiquant_compile_research_portfolio",
        "digiquant_pipeline_delegate",
        "digiquant_run_pipeline",
    }
)

# Pinned per-file allow-list: path relative to <package>/src -> why the file is
# allowed to reference List X symbols at L1, and which leaf removes the pin.
# Commercial-by-table files are pinned until the leaf that moves them into
# commercial/ (the sweep skips commercial/ paths, so the pin drops with the
# move). Mixed files are pinned until their List X defs move. Pure data-model
# fields the applied table ruled MIT stay pinned permanently.
ALLOW_LIST: dict[str, str] = {
    # whole-file commercial (applied table r3) — moves to digigraph.commercial in L4/L5:
    "digigraph/graph/product_graphs.py": (
        "commercial; PRODUCT_GRAPH_SPECS Names at :36, :98, :102, :174 — moves in L4"
    ),
    "digigraph/trading_profile.py": "commercial (List X constraint vocabulary) — moves in L4",
    "digigraph/graph/nodes.py": "whole-file commercial (53% share) — moves in L5",
    # mixed → split (plan-listed at r3 start) — List X defs move in L7:
    "digigraph/graph/research.py": "mixed; quant defs move to commercial/research_quant.py in L7",
    "digigraph/workflow.py": "mixed; :46-48 + :55-67 move to commercial/backtest_status.py in L7",
    "digigraph/model_config.py": "mixed; DigiquantModelsConfig block moves in L7",
    # mixed MIT after the L3 :30 hook; local strategy_params refs feed the hooked def:
    "digigraph/graph/research_brief.py": "MIT after the L3 profiling_questions_hook; local refs stay",
    # MIT by the applied table (data-model fields only), pinned permanently:
    "digigraph/graph/state.py": "MIT; TypedDict fields strategy_params :28, optimization_constraints :43",
    "digigraph/models.py": "MIT; request-model Field strategy_params :155",
    "digigraph/research_brief_models.py": "MIT (T6); local strategy_params in the patch builder :89-90",
}


def _iter_package_py_files() -> list[tuple[Path, str]]:
    """Yield (path, package-relative posix path) for every .py in the MIT layers.

    Any path with a ``commercial`` segment is skipped: once the later leaves
    segregate the commercial subpackages, those files are out of scope for the
    MIT contract (their own proprietary LICENSE governs them).
    """
    found: list[tuple[Path, str]] = []
    for package in PACKAGES:
        src = REPO_ROOT / package / "src"
        for path in sorted(src.rglob("*.py")):
            rel = path.relative_to(src)
            if "commercial" in rel.parts:
                continue
            # rel already starts with the package name (src root is <pkg>/src).
            found.append((path, rel.as_posix()))
    return found


def _list_x_references(path: Path) -> list[tuple[int, str]]:
    """Return [(line, symbol)] for every AST Name/Attribute occurrence of a List X symbol."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in LIST_X_SYMBOLS:
            hits.append((node.lineno, node.id))
        elif isinstance(node, ast.Attribute) and node.attr in LIST_X_SYMBOLS:
            hits.append((node.lineno, node.attr))
    return hits


def test_mit_paths_have_no_list_x_symbol_references() -> None:
    offenders: list[str] = []
    for path, rel in _iter_package_py_files():
        if rel in ALLOW_LIST:
            continue
        for line, symbol in _list_x_references(path):
            offenders.append(f"{rel}:{line}: List X symbol {symbol!r}")
    assert not offenders, (
        "List X symbol references outside the pinned allow-list "
        "(see ALLOW_LIST in this file):\n" + "\n".join(offenders)
    )


def _lint_imports_binary() -> str:
    candidate = Path(sys.executable).parent / "lint-imports"
    if candidate.exists():
        return str(candidate)
    found = shutil.which("lint-imports")
    assert found, "lint-imports not found next to the venv python or on PATH (dev group)"
    return found


@pytest.mark.parametrize("package", PACKAGES)
def test_lint_imports_contract_kept(package: str) -> None:
    """``lint-imports`` in each package dir must exit 0 (contract KEPT)."""
    result = subprocess.run(
        [_lint_imports_binary()],
        cwd=REPO_ROOT / package,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        f"lint-imports failed in {package}/ (rc={result.returncode}):\n"
        f"{result.stdout}\n{result.stderr}"
    )
    assert "0 broken" in result.stdout, result.stdout


# L2 — the re-export seams resolve lazily (PEP 562). Each case is (module whose
# import must stay cheap, commercial module that import must NOT pull, the
# re-exported names that must still resolve). A fresh interpreter per case: the
# pytest process has imported far too much to observe what one package import
# actually pulls in.
LAZY_REEXPORT_CASES = (
    (
        "digigraph.graph",
        "digigraph.graph.product_graphs",
        ("ProductGraphRunRequest", "list_product_graphs", "run_product_graph"),
    ),
    (
        "digigraph.vertical_orchestrator",
        "digigraph.vertical_orchestrator.digiquant_hub",
        ("fetch_digiquant_tool_dicts", "invoke_digiquant_tool"),
    ),
    (
        "digigraph.orchestration.builtin",
        "digigraph.vertical_orchestrator.digiquant_hub",
        ("fetch_digiquant_tool_dicts", "invoke_digiquant_tool"),
    ),
)


@pytest.mark.parametrize(("importer", "commercial_module", "names"), LAZY_REEXPORT_CASES)
def test_reexport_seams_are_lazy(
    importer: str, commercial_module: str, names: tuple[str, ...]
) -> None:
    """Importing the MIT module must not pull the commercial re-export target.

    The last assertion is the other half of the proof: touching the names does
    pull it, so a shim can never pass this test by simply being broken.
    """
    eager_message = f"{commercial_module} was imported eagerly by `import {importer}`"
    script = "\n".join(
        [
            "import sys",
            f"import {importer}",
            f"eager = {commercial_module!r}",
            f"assert eager not in sys.modules, {eager_message!r}",
            f"from {importer} import {', '.join(names)}",
            "# the shim resolved every name, and only then imported the module:",
            "assert eager in sys.modules, f'{eager} still absent after resolving every name'",
        ]
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        f"lazy re-export seam broken for `import {importer}` (rc={result.returncode}):\n"
        f"{result.stdout}\n{result.stderr}"
    )
