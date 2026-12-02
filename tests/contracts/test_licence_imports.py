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
import importlib
import shutil
import subprocess
import sys
from collections.abc import Iterator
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


# ── L3 — the hook layer ──────────────────────────────────────────────────────
#
# After L3 neither package imports its commercial target: each of the 12
# violation sites calls a hook in ``digigraph.hooks`` / ``digivault.hooks``, and
# the commercial package (when installed) registers the real implementation
# through the ``digigraph.commercial_hooks`` / ``digivault.commercial_hooks``
# entry-point group. An entry-point load is *data*, not an import edge, so the
# contracts above stay green while enforcement stays real for a commercial
# install. These tests pin both halves: unset hooks must be no-op or
# refuse-closed, and a registered hook must be what the call site reaches — a
# default that quietly allowed what the commercial package refuses would pass
# every check above.


@pytest.fixture
def mit_build() -> Iterator[None]:
    """Run with every hook unregistered — the MIT build's own defaults.

    The suite registers the real implementations (``tests/commercial_hooks.py``)
    so the rest of the tree behaves as it does in a commercial install; this
    fixture is what makes "hooks unset" observable, and it restores the
    registered set afterwards so the session is unchanged for other tests.
    """
    from digigraph import hooks as graph_hooks
    from digivault import hooks as vault_hooks

    saved = (graph_hooks.registered(), vault_hooks.registered())
    graph_hooks.unregister_all()
    vault_hooks.unregister_all()
    try:
        yield
    finally:
        for module, snapshot in ((graph_hooks, saved[0]), (vault_hooks, saved[1])):
            module.unregister_all()
            for name, implementation in snapshot.items():
                module.register(name, implementation)


def test_mit_build_node_hooks_refuse_closed(mit_build: None) -> None:
    """No commercial package ⇒ the three quant nodes refuse, never silently pass."""
    from digigraph import hooks

    expected = {"error": "commercial package not installed"}
    for name in ("backtest_node", "optimize_node", "strategy_validator_node"):
        assert getattr(hooks, name)({}) == expected, name


def test_mit_build_workflow_success_and_profiling_are_refuse_closed(mit_build: None) -> None:
    """``workflow``/``research_brief`` defaults never invent a success or a question set."""
    from digigraph import hooks

    assert hooks.backtest_success({"status": "ok"}) is False
    assert hooks.backtest_success({"status": "partial"}) is False
    assert hooks.profiling_questions(object(), None) == []


def test_mit_build_license_gates_refuse_when_the_capability_is_requested(
    mit_build: None,
) -> None:
    """A requested hosted capability is refused; a plain request is untouched.

    Strictly never weaker than the commercial gate: the opt-in / corpus-header
    checks the gate used to make before touching licence code still return
    silently, and everything past them refuses rather than allowing.
    """
    from digigraph import hooks

    # plain inference never reaches a check
    assert hooks.enforce_web_search_license({}, enabled=False) is None
    assert hooks.enforce_corpus_license({}, headers_effective=True) is None
    # map-authoritative deployments ignore client headers, so the corpus gate stays open
    assert (
        hooks.enforce_corpus_license({"x-digi-corpus-index": "acme"}, headers_effective=False)
        is None
    )

    with pytest.raises(hooks.LicenseScopeDenied) as web:
        hooks.enforce_web_search_license({}, enabled=True)
    assert web.value.missing_scope == "hosted-web-search"
    with pytest.raises(hooks.LicenseScopeDenied) as corpus:
        hooks.enforce_corpus_license({"x-digi-corpus-index": "acme"}, headers_effective=True)
    assert corpus.value.missing_scope == "digisearch-corpus"

    response = hooks.denial_response("hosted-web-search")
    assert response.status_code == 403


def test_mit_build_corpus_and_skill_defaults_are_empty(
    mit_build: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No tenant routing without the commercial map — and a *set* map fails closed."""
    from digigraph import hooks

    selection = hooks.corpus_map_load({}, None)
    assert selection.map_configured is False
    assert selection.digisearch_index is None
    assert selection.vault_path_prefix is None
    assert selection.research_system_prompt is None
    assert selection.lock_session_controls is False
    assert dict(selection.digisearch_tools) == {}
    assert hooks.tenant_skill_ids("acme", None) == ()

    monkeypatch.setenv("DIGI_TENANT_CORPUS_MAP", '{"acme": {}}')
    with pytest.raises(hooks.CorpusMapError):
        hooks.corpus_map_load({}, "acme")


def test_mit_build_product_graphs_router_is_404(mit_build: None) -> None:
    """The digiquant product-graph endpoints are commercial: absent ⇒ 404."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from digigraph import hooks

    probe = FastAPI()
    probe.include_router(hooks.product_graphs_router())
    client = TestClient(probe)
    assert client.get("/v1/product_graphs").status_code == 404
    assert client.post("/v1/product_graphs/research_portfolio/runs", json={}).status_code == 404


def test_mit_build_delegate_tools_register_nothing(mit_build: None) -> None:
    """Default matches ``federated_hub_enabled()`` false: no digiquant delegate tool."""
    from digigraph import hooks

    registered: list[tuple[object, ...]] = []
    hooks.register_delegate_tools(lambda *args, **kwargs: registered.append(args))
    assert registered == []


def test_mit_build_auth_and_mcp_defaults_refuse(mit_build: None) -> None:
    """Without the auth implementation, only the liveness probe answers; MCP refuses."""
    from fastapi.testclient import TestClient

    from digigraph import hooks

    app_probe = _probe_app()
    hooks.digi_auth_middleware(app_probe)
    client = TestClient(app_probe)
    assert client.get("/healthz").status_code == 200
    refused = client.post("/v1/chat/completions", json={})
    assert refused.status_code == 503
    assert refused.json()["code"] == "commercial_package_not_installed"

    with pytest.raises(hooks.McpAuthRefused):
        hooks.mcp_bearer_verify("opaque-token", "digigraph:mcp")


def _probe_app():
    from fastapi import FastAPI

    probe = FastAPI()

    @probe.get("/healthz")
    def _healthz() -> dict[str, bool]:
        return {"ok": True}

    @probe.post("/v1/chat/completions")
    def _chat() -> dict[str, bool]:
        return {"ok": True}

    return probe


def test_mit_build_digivault_tenant_seams_refuse(
    mit_build: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """digivault: unset map ⇒ no tenant binding needed; a *set* map fails closed."""
    from digivault import hooks as vault_hooks

    # no map: single-tenant deployment, nothing to bind (today's behaviour)
    assert vault_hooks.enforce_tenant_path_prefix(None, "") is None
    assert vault_hooks.mapped_tenant_path_prefix(None) is None
    # a set map is a multi-tenant deployment this build cannot verify
    monkeypatch.setenv("DIGI_TENANT_CORPUS_MAP", '{"acme": "vault/acme"}')
    with pytest.raises(vault_hooks.TenantScopeDenied):
        vault_hooks.enforce_tenant_path_prefix("acme", "vault/other")
    with pytest.raises(vault_hooks.TenantScopeDenied):
        vault_hooks.mapped_tenant_path_prefix("acme")

    # MCP: an unsigned session needs no binding; a bearer token must be verified
    monkeypatch.delenv("DIGI_TENANT_CORPUS_MAP", raising=False)
    assert vault_hooks.mcp_tenant_resolve(None, "vault/acme") == "vault/acme"
    with pytest.raises(vault_hooks.McpTenantRefused):
        vault_hooks.mcp_tenant_resolve("Bearer opaque", "vault/acme")
    # no digikey scope vocabulary in the MIT build ⇒ a required scope is never granted
    assert vault_hooks.scope_grants_required([], ["digivault:write"]) is False


def test_registered_hook_is_what_the_call_site_reaches(mit_build: None) -> None:
    """The seam is not decoration: a registered hook is what the MIT call site uses."""
    from digigraph.http_api import context

    from digigraph import hooks

    hooks.register("tenant_skill_ids", lambda tenant_slug, corpus_map: ("acme/skills/one",))
    assert context._tenant_skills("acme", {}) == ("acme", ["acme/skills/one"])


def test_entrypoint_group_registers_the_commercial_hooks(
    mit_build: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documented commercial registration path works without a real commercial package.

    A throwaway distribution on ``sys.path`` declares one ``digigraph.commercial_hooks``
    entry point, which is exactly what ``digigraph.commercial`` will declare in L4;
    ``load_entrypoint_hooks`` must pick it up and the hook must then dispatch to it.
    """
    from digigraph import hooks

    (tmp_path / "licence_probe_plugin.py").write_text(
        "def backtest_success(backtest):\n    return True\n",
        encoding="utf-8",
    )
    dist_info = tmp_path / "licence_probe_plugin-0.0.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: licence-probe-plugin\nVersion: 0.0.0\n",
        encoding="utf-8",
    )
    (dist_info / "entry_points.txt").write_text(
        f"[{hooks.ENTRYPOINT_GROUP}]\nbacktest_success = licence_probe_plugin:backtest_success\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    try:
        assert hooks.load_entrypoint_hooks() >= 1
        assert hooks.backtest_success({"status": "error"}) is True
    finally:
        sys.modules.pop("licence_probe_plugin", None)
