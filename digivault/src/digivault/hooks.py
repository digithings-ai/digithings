"""Licence hooks — the MIT side of the digivault commercial seam (L3 of the r3 SPLIT PLAN).

``digivault`` stays MIT, so it may never import the commercial modules
(``digivault.tenant_scope``, the verification half of ``digivault.mcp_tenant``,
``digikey``). The vault-CRUD API itself is generic, so the sites that need that
code call a **hook** here instead:

* the two tenant-prefix seams (``enforce_tenant_path_prefix``,
  ``mapped_tenant_path_prefix``) that bind a caller's ``path_prefix`` to its
  tenant;
* the MCP path-prefix binding (``mcp_tenant_resolve``);
* the digikey auth middleware and the scope check the mutating-tool route adds;
* (L8 adds the split ``mcp_tenant`` verification block behind the same seam.)

Two ways into the registry:

* :func:`register` — used by tests and by the throwaway probe in the contract
  suite.
* :func:`load_entrypoint_hooks` — the real path: ``digivault.commercial``
  declares one entry point per hook in the ``digivault.commercial_hooks``
  group, and the server calls this at startup. An entry-point load is *data*,
  not an import edge, which is what keeps ``lint-imports`` green while a
  commercial install still enforces.

Every default is no-op or refuse-closed, and never weaker than the
implementation it stands in for. The dividing line is ``DIGI_TENANT_CORPUS_MAP``:
unset means single-tenant, where today's code is already a no-op and a MIT build
needs no binding; **set** means a multi-tenant deployment this build cannot
verify, so it fails closed instead of serving an unbound prefix. An
``Authorization`` header is the same kind of line for the MCP seam — an unsigned
stdio session needs no binding, a bearer token must be verified or refused.
"""

from __future__ import annotations

import importlib.metadata
import logging
import os
from collections.abc import Callable, Iterable
from typing import Any

logger = logging.getLogger(__name__)

ENTRYPOINT_GROUP = "digivault.commercial_hooks"
"""``importlib.metadata`` group ``digivault.commercial`` registers its hooks in."""

TENANT_CORPUS_MAP_ENV = "DIGI_TENANT_CORPUS_MAP"
"""The multi-tenant map: unset is single-tenant, set is enforcement this build lacks."""

REQUIRE_TENANT_MAP_ENV = "DIGIVAULT_REQUIRE_TENANT_MAP"
"""Managed deployments set this to ``1``: no map is then a misconfiguration, not single-tenant."""

_implementations: dict[str, Callable[..., Any]] = {}
_entrypoints_loaded = False


# ── registry ────────────────────────────────────────────────────────────────
def register(name: str, implementation: Callable[..., Any]) -> None:
    """Register *implementation* for hook *name*, replacing any earlier one."""
    _implementations[name] = implementation


def registered() -> dict[str, Callable[..., Any]]:
    """A copy of the registered hooks — for tests and diagnostics."""
    return dict(_implementations)


def unregister_all() -> None:
    """Drop every registration, returning the interpreter to the MIT defaults.

    Also clears the once-only load latch, so a later
    :func:`ensure_entrypoint_hooks` scans again — that is what lets the contract
    tests observe the unregistered build and then the registered one.
    """
    global _entrypoints_loaded
    _implementations.clear()
    _entrypoints_loaded = False


def load_entrypoint_hooks(
    group: str = ENTRYPOINT_GROUP, *, entry_points: Iterable[Any] | None = None
) -> int:
    """Register every hook a commercial distribution declares. Returns the count.

    Each entry point is named after a hook in this module and loads to its
    implementation. A broken entry point is logged and skipped — one bad
    declaration must not stop the server, and the skipped hook keeps its
    refuse-closed default.
    """
    sources = (
        entry_points if entry_points is not None else importlib.metadata.entry_points(group=group)
    )
    loaded = 0
    for entry_point in sources:
        try:
            implementation = entry_point.load()
        except Exception:
            logger.warning(
                "commercial hook %r failed to load; keeping the MIT default",
                entry_point.name,
                exc_info=True,
            )
            continue
        register(entry_point.name, implementation)
        loaded += 1
    if not loaded:
        logger.debug("no %s entry points found; using MIT hook defaults", group)
    return loaded


def ensure_entrypoint_hooks() -> int:
    """Load the commercial entry points at most once per process.

    The MIT call sites cannot assume an HTTP server did it for them: importing
    ``tool_dispatch`` or an MCP entry point directly has to get real
    implementations too. Every such site calls this, which is a single registry
    check after the first call.
    """
    global _entrypoints_loaded
    if _entrypoints_loaded:
        return 0
    _entrypoints_loaded = True
    return load_entrypoint_hooks()


def _implementation(name: str) -> Callable[..., Any] | None:
    return _implementations.get(name)


# ── refusals ────────────────────────────────────────────────────────────────
class TenantScopeDenied(Exception):
    """A caller named a prefix this build cannot prove it is entitled to (HTTP 403).

    Mirrors the commercial ``tenant_scope`` 403 (``#2265``/``#2298``): the
    request is refused, never served unbound.
    """


class McpTenantRefused(Exception):
    """An MCP tool call's path prefix could not be bound to a verified tenant.

    Mirrors ``digivault.mcp_tenant.McpTenantRefused``: ``tool_dispatch`` turns
    it into the tool's ``[digivault error: …]`` string, so the refusal reaches
    the model instead of a stack trace.
    """


def _tenant_map_configured(raw_map: str | None = None) -> bool:
    """True when this deployment claims tenant binding, so the default must refuse.

    Mirrors ``tenant_scope._load_tenant_prefix_map``'s "is there a map at all"
    test: an explicit *raw_map*, a non-empty ``DIGI_TENANT_CORPUS_MAP``, or
    ``DIGIVAULT_REQUIRE_TENANT_MAP=1`` (a managed deployment where a missing map
    is a misconfiguration, not single-tenant mode). Missing any of them is the
    genuine single-tenant case, where the no-op default is today's behaviour.
    """
    if (raw_map or "").strip():
        return True
    if (os.environ.get(TENANT_CORPUS_MAP_ENV) or "").strip():
        return True
    return (os.environ.get(REQUIRE_TENANT_MAP_ENV) or "").strip() == "1"


# ── tenant path prefix (commercial tenant_scope) ────────────────────────────
def enforce_tenant_path_prefix(
    tenant_slug: str | None, path_prefix: str | None, *, raw_map: str | None = None
) -> None:
    """Bind *path_prefix* to the caller's tenant, or raise :class:`TenantScopeDenied`.

    Default is the no-op single-tenant behaviour — a MIT build has no map, and
    the commercial seam is itself a no-op when the map is unset — unless this
    deployment claims tenant binding (:func:`_tenant_map_configured`): then this
    build cannot check the binding and refuses.
    """
    implementation = _implementation("enforce_tenant_path_prefix")
    if implementation is not None:
        implementation(tenant_slug, path_prefix, raw_map=raw_map)
        return
    if _tenant_map_configured(raw_map):
        raise TenantScopeDenied(
            f"{TENANT_CORPUS_MAP_ENV} is set but the commercial package is not installed; "
            "refusing an unverified tenant path prefix"
        )


def mapped_tenant_path_prefix(tenant_slug: str | None, *, raw_map: str | None = None) -> str | None:
    """The tenant's mapped vault prefix, or ``None`` when no map is configured.

    Refuse-closed under a configured map: a tenant absent from it, or a map that
    is set but unusable, must never resolve to "no prefix" (that would be an
    unscoped read).
    """
    implementation = _implementation("mapped_tenant_path_prefix")
    if implementation is not None:
        return implementation(tenant_slug, raw_map=raw_map)
    if _tenant_map_configured(raw_map):
        raise TenantScopeDenied(
            f"{TENANT_CORPUS_MAP_ENV} is set but the commercial package is not installed; "
            "refusing to resolve a tenant prefix without its map"
        )
    return None


# ── MCP transport (commercial mcp_tenant verification) ──────────────────────
def mcp_tenant_resolve(authorization: str | None, requested: str | None) -> str | None:
    """The ``path_prefix`` an MCP tool call may use, or raise :class:`McpTenantRefused`.

    No ``Authorization`` header means an unsigned stdio session, which needed no
    binding before the ``#6648`` fix either, so *requested* passes through. A
    bearer token is exactly the case this build cannot verify, so it refuses —
    never trusting an unverified tenant's header.
    """
    implementation = _implementation("mcp_tenant_resolve")
    if implementation is not None:
        return implementation(authorization, requested)
    if (authorization or "").strip():
        raise McpTenantRefused("commercial package not installed; cannot verify a bearer token")
    return requested


# ── digikey auth + scopes ───────────────────────────────────────────────────
def digi_auth_middleware(app: Any) -> None:
    """Install the digikey auth middleware on *app*.

    Default is refuse-closed for the same reason as digigraph's: a build without
    the auth implementation cannot authorize a caller, and serving requests
    unauthenticated would be strictly weaker than the middleware this stands in
    for. Only the liveness probe answers.
    """
    implementation = _implementation("digi_auth_middleware")
    if implementation is not None:
        implementation(app)
        return
    from fastapi.responses import JSONResponse
    from starlette.middleware.base import BaseHTTPMiddleware

    class _RefuseClosedAuth(BaseHTTPMiddleware):
        async def dispatch(self, request: Any, call_next: Any) -> Any:
            if request.url.path in ("/healthz", "/health"):
                return await call_next(request)
            return JSONResponse(
                status_code=503,
                content={
                    "code": "commercial_package_not_installed",
                    "message": (
                        "Authentication is provided by the digivault commercial package; "
                        "this build cannot verify a caller."
                    ),
                },
            )

    app.add_middleware(_RefuseClosedAuth)


def scope_grants_required(granted: list[str], required: list[str]) -> bool:
    """True when every required scope is granted — the digikey scope vocabulary.

    Refuse-closed: without the scope implementation this build grants nothing,
    so a mutating tool call that needs a scope is refused (403) rather than
    allowed. The commercial implementation is ``digikey.scopes.scope_grants_required``,
    which is wildcard-aware.
    """
    implementation = _implementation("scope_grants_required")
    if implementation is None:
        return False
    return bool(implementation(granted, required))
