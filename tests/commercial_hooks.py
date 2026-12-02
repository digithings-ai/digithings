"""Register the commercial hook implementations the test suite needs (L3).

``digigraph.hooks`` / ``digivault.hooks`` are the MIT side of the licence split:
the call sites reach their commercial target through a hook, so no MIT module
imports it. In a commercial install ``digigraph.commercial`` /
``digivault.commercial`` declare those hooks as entry points and the server
calls ``load_entrypoint_hooks()`` at startup. Until those packages exist (L4-L8)
the implementations still live at their *current* paths, so this module is the
stand-in: it registers them once, at test-session start, and every existing test
keeps seeing the real behaviour.

Two things are therefore here rather than in a source module:

* the adapters that translate between a commercial type and the hook contract
  the MIT side declares (``CorpusSelection``, ``hooks.LicenseScopeDenied``,
  ``hooks.McpTenantRefused``). Each one disappears as its leaf moves the real
  code into ``commercial/`` and retargets the import;
* the MCP bearer verification block, copied verbatim from the deleted
  ``digigraph.mcp_server`` body — production code cannot keep it (that is the
  import edge L3 removes) and L6 moves it into the commercial package, so this
  is the only place it can live in the meantime. ``tests/dg/test_mcp_server.py``
  exercises it through ``mcp_server._authorize_mcp_headers``, which is why the
  copy has to stay behaviourally identical.

Registration is idempotent and is invoked from the root ``tests/conftest.py``:
the hooks are process-global and several suites outside ``tests/dg`` /
``tests/dv`` import the app (``tests/digigraph`` asserts middleware order,
``tests/integration`` asserts 401/403), so registering per directory would leave
those suites on the refuse-closed defaults.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_registered = False


def register_all() -> None:
    """Register every commercial hook implementation from its current path."""
    global _registered
    if _registered:
        return
    register_digigraph()
    register_digivault()
    _registered = True


def register_digigraph() -> None:
    from digigraph.graph import nodes, product_graphs
    from digigraph.orchestration import federated_tools
    from digigraph.trading_profile import profiling_questions_for_workflow
    from digigraph.workflow import _backtest_success

    from digigraph import hooks

    hooks.register("backtest_node", nodes.backtest_node)
    hooks.register("optimize_node", nodes.optimize_node)
    hooks.register("strategy_validator_node", nodes.strategy_validator_node)
    hooks.register("backtest_success", _backtest_success)
    hooks.register("profiling_questions", profiling_questions_for_workflow)
    hooks.register("product_graphs_router", product_graphs.build_router)
    hooks.register("corpus_map_load", _corpus_map_load)
    hooks.register("tenant_skill_ids", _tenant_skill_ids)
    hooks.register("enforce_web_search_license", _web_search_license)
    hooks.register("enforce_corpus_license", _corpus_license)
    hooks.register("digi_auth_middleware", _digigraph_auth_middleware)
    hooks.register("mcp_bearer_verify", _mcp_bearer_verify)
    hooks.register(
        "register_delegate_tools",
        lambda register_tool: register_tool(
            "digiquant_pipeline_delegate",
            None,
            federated_tools._handle_digiquant_pipeline_delegate,
            tags={"delegate", "parallel_safe"},
            schema_factory=federated_tools._schema_digiquant_pipeline_delegate,
        ),
    )


def _corpus_map_load(headers: Any, tenant_slug: str | None) -> Any:
    """Load the map and resolve this request's override, in MIT-owned terms."""
    from digigraph.corpus_routing import (
        TenantCorpusMapError,
        load_tenant_corpus_map,
        resolve_corpus_override,
    )

    from digigraph import hooks

    try:
        corpus_map = load_tenant_corpus_map()
    except TenantCorpusMapError as exc:
        raise hooks.CorpusMapError(str(exc)) from exc
    override = resolve_corpus_override(
        headers=headers, tenant_slug=tenant_slug, corpus_map=corpus_map
    )
    return hooks.selection_from(override, corpus_map=corpus_map)


def _tenant_skill_ids(tenant_slug: str | None, corpus_map: Any = None) -> tuple[str, ...]:
    from digigraph.corpus_routing import tenant_skill_ids

    return tuple(tenant_skill_ids(tenant_slug, corpus_map))


def _web_search_license(headers: Any, *, enabled: bool) -> None:
    from digigraph.http_api import license_gate

    from digigraph import hooks

    try:
        license_gate.enforce_web_search_license(headers, enabled=enabled)
    except license_gate.LicenseScopeDenied as exc:
        raise hooks.LicenseScopeDenied(exc.missing_scope) from exc


def _corpus_license(headers: Any, *, headers_effective: bool = True) -> None:
    from digigraph.http_api import license_gate

    from digigraph import hooks

    try:
        license_gate.enforce_corpus_license(headers, headers_effective=headers_effective)
    except license_gate.LicenseScopeDenied as exc:
        raise hooks.LicenseScopeDenied(exc.missing_scope) from exc


def _digigraph_auth_middleware(app: Any) -> None:
    from digikey.integrations.service_middleware import (
        DigiAuthMiddleware,
        digigraph_path_scopes,
    )

    app.add_middleware(DigiAuthMiddleware, service="digigraph", path_scopes=digigraph_path_scopes)


def _mcp_bearer_verify(token: str, required_scope: str) -> None:
    """The verification block L3 removed from ``digigraph.mcp_server`` (see module docstring)."""
    import jwt
    from digikey.jwt_verify import JwtVerificationError, decode_token
    from digikey.scopes import scope_grants_required

    from digigraph import hooks
    from digikey import blocklist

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


def register_digivault() -> None:
    from digivault import hooks

    hooks.register("enforce_tenant_path_prefix", _enforce_tenant_path_prefix)
    hooks.register("mapped_tenant_path_prefix", _mapped_tenant_path_prefix)
    hooks.register("mcp_tenant_resolve", _mcp_tenant_resolve)
    hooks.register("digi_auth_middleware", _digivault_auth_middleware)
    hooks.register("scope_grants_required", _scope_grants_required)


def _enforce_tenant_path_prefix(tenant_slug: str | None, path_prefix: str | None) -> None:
    from digivault.tenant_scope import enforce_tenant_path_prefix

    enforce_tenant_path_prefix(tenant_slug, path_prefix)


def _mapped_tenant_path_prefix(
    tenant_slug: str | None, *, raw_map: str | None = None
) -> str | None:
    from digivault.tenant_scope import mapped_tenant_path_prefix

    return mapped_tenant_path_prefix(tenant_slug, raw_map=raw_map)


def _mcp_tenant_resolve(authorization: str | None, requested: str | None) -> str | None:
    from digivault.mcp_tenant import McpTenantRefused, resolve_mcp_path_prefix

    from digivault import hooks

    try:
        return resolve_mcp_path_prefix(authorization, requested)
    except McpTenantRefused as exc:
        raise hooks.McpTenantRefused(str(exc)) from exc


def _digivault_auth_middleware(app: Any) -> None:
    from digikey.integrations.service_middleware import DigiAuthMiddleware
    from digivault.path_scopes import digivault_path_scopes

    app.add_middleware(DigiAuthMiddleware, service="digivault", path_scopes=digivault_path_scopes)


def _scope_grants_required(granted: list[str], required: list[str]) -> bool:
    from digikey.scopes import scope_grants_required

    return scope_grants_required(granted, required)
