"""The commercial implementations of the digigraph hooks (r3 SPLIT PLAN, L3).

``digigraph/hooks.py`` is the MIT side of the seam: it declares each hook name,
a refuse-closed/no-op default, and an entry-point group. This module *is* the
commercial side — one function per hook, named after it, registered through
``[project.entry-points."digigraph.commercial_hooks"]`` in
``digigraph/pyproject.toml``. Nothing here is imported by MIT code; the
registration is data (``importlib.metadata``), so the import contract stays
green while a real install still enforces.

Each implementation is imported inside its hook rather than at module import,
so loading the registry costs nothing. Where the implementation still lives at
its old MIT path the function below is a thin adapter converting between a
commercial type and the hook contract (``CorpusSelection``,
``hooks.LicenseScopeDenied``, ``hooks.McpAuthRefused``,
``hooks.CorpusMapError``); L4 moved cluster A into this package, and L5-L7 move
the rest: each adapter's own docstring names the leaf.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


# ── graph nodes (L5 moves graph/nodes.py into this package) ─────────────────
def backtest_node(state: Any) -> dict:
    """Run the digiquant backtest node."""
    from digigraph.graph.nodes import backtest_node as implementation

    return implementation(state)


def optimize_node(state: Any) -> dict:
    """Run the digiquant optimize node."""
    from digigraph.graph.nodes import optimize_node as implementation

    return implementation(state)


def strategy_validator_node(state: Any) -> dict:
    """Validate quant inputs ahead of digiquant."""
    from digigraph.graph.nodes import strategy_validator_node as implementation

    return implementation(state)


# ── backtest status vocabulary (L7 moves the def to backtest_status.py) ─────
def backtest_success(backtest: Any) -> bool:
    """Whether a digiquant ``BacktestResult`` is a *completed* backtest.

    Registered here so the MIT default (always ``False``) never decides a real
    run's success: ``workflow.py`` calls this for any run that produced a
    backtest result. L7 moves ``_backtest_success`` out of ``workflow.py`` and
    this adapter becomes a direct import of it.
    """
    from digigraph.workflow import _backtest_success

    return _backtest_success(backtest)


# ── trading profile (trading_profile.py moved here in L4) ───────────────────
def profiling_questions(brief: Any, trading_profile: Any) -> list:
    """The profile questions a research brief should ask."""
    from digigraph.commercial.trading_profile import profiling_questions_for_workflow

    return profiling_questions_for_workflow(brief, trading_profile)


# ── tenant corpus routing (L6 moves corpus_routing.py) ──────────────────────
def corpus_map_load(headers: Any, tenant_slug: str | None) -> Any:
    """Load ``DIGI_TENANT_CORPUS_MAP`` and resolve this request's override.

    A set-but-broken map raises :class:`digigraph.hooks.CorpusMapError` (HTTP
    503) rather than being treated as unset, which would re-enable the
    client-supplied corpus headers the map exists to override.
    """
    from digigraph import hooks
    from digigraph.corpus_routing import (
        TenantCorpusMapError,
        load_tenant_corpus_map,
        resolve_corpus_override,
    )

    try:
        corpus_map = load_tenant_corpus_map()
    except TenantCorpusMapError as exc:
        raise hooks.CorpusMapError(str(exc)) from exc
    override = resolve_corpus_override(
        headers=headers, tenant_slug=tenant_slug, corpus_map=corpus_map
    )
    return hooks.selection_from(override, corpus_map=corpus_map)


def tenant_skill_ids(tenant_slug: str | None, corpus_map: Any = None) -> tuple[str, ...]:
    """The skill document ids one tenant may read."""
    from digigraph.corpus_routing import tenant_skill_ids as implementation

    return tuple(implementation(tenant_slug, corpus_map))


# ── hosted licence gates (L6 moves http_api/license_gate.py) ────────────────
def enforce_web_search_license(headers: Any, *, enabled: bool) -> None:
    """Refuse web-search-gated turns without the ``hosted-web-search`` scope."""
    from digigraph import hooks
    from digigraph.http_api import license_gate

    try:
        license_gate.enforce_web_search_license(headers, enabled=enabled)
    except license_gate.LicenseScopeDenied as exc:
        raise hooks.LicenseScopeDenied(exc.missing_scope) from exc


def enforce_corpus_license(headers: Any, *, headers_effective: bool = True) -> None:
    """Refuse corpus/vault-routed turns without the ``digisearch-corpus`` scope."""
    from digigraph import hooks
    from digigraph.http_api import license_gate

    try:
        license_gate.enforce_corpus_license(headers, headers_effective=headers_effective)
    except license_gate.LicenseScopeDenied as exc:
        raise hooks.LicenseScopeDenied(exc.missing_scope) from exc


# ── digikey auth (L9 drops the digikey dependency; the middleware stays here) ─
def digi_auth_middleware(app: Any) -> None:
    """Mount ``DigiAuthMiddleware`` on *app*, with digigraph's path-scope map."""
    from digikey.integrations.service_middleware import (
        DigiAuthMiddleware,
        digigraph_path_scopes,
    )

    app.add_middleware(DigiAuthMiddleware, service="digigraph", path_scopes=digigraph_path_scopes)


def mcp_bearer_verify(token: str, required_scope: str) -> None:
    """Verify an MCP bearer token and its scope, or raise ``McpAuthRefused``.

    Mirrors ``DigiAuthMiddleware``: ``decode_token`` validates signature,
    issuer, audience and exp; ``blocklist`` applies the same fail-closed
    revocation policy (including ``DIGIKEY_REQUIRE_BLOCKLIST=1``); scope
    matching uses the shared wildcard-aware ``scope_grants_required``.
    """
    import jwt
    from digikey import blocklist
    from digikey.jwt_verify import JwtVerificationError, decode_token
    from digikey.scopes import scope_grants_required

    from digigraph import hooks

    try:
        claims = decode_token(token)
    except (jwt.PyJWTError, JwtVerificationError) as exc:
        raise hooks.McpAuthRefused("Invalid or expired bearer token") from exc
    # Post-signature revocation check, mirroring DigiAuthMiddleware: fail closed
    # when the blocklist policy is unmet or the backend is unreachable.
    if claims.jti:
        try:
            blocklist.assert_blocklist_ready()
        except blocklist.BlocklistUnavailable as exc:
            raise hooks.McpAuthRefused("Auth backend temporarily unavailable") from exc
    if claims.jti and blocklist.is_configured():
        try:
            if blocklist.is_blocked(claims.jti):
                raise hooks.McpAuthRefused("Token has been revoked")
        except blocklist.BlocklistUnavailable as exc:
            raise hooks.McpAuthRefused("Auth backend temporarily unavailable") from exc
    if not scope_grants_required(claims.scopes, [required_scope]):
        raise hooks.McpAuthRefused(f"Insufficient scope: {required_scope} required")


# ── orchestration (federated_tools.py moved here in L4) ─────────────────────
def register_delegate_tools(register_tool: Any) -> None:
    """Register the digiquant delegate tool with *register_tool*."""
    from digigraph.commercial import federated_tools

    register_tool(
        "digiquant_pipeline_delegate",
        None,
        federated_tools._handle_digiquant_pipeline_delegate,
        tags={"delegate", "parallel_safe"},
        schema_factory=federated_tools._schema_digiquant_pipeline_delegate,
    )


# ── HTTP surface (product_graphs.py moved here in L4) ───────────────────────
def product_graphs_router() -> Any:
    """The ``/v1/product_graphs`` routes."""
    from digigraph.commercial.product_graphs import build_router

    return build_router()
