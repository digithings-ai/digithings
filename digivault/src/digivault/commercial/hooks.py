"""The commercial implementations of the digivault hooks (r3 SPLIT PLAN, L3).

``digivault/hooks.py`` is the MIT side of the seam: it declares each hook name,
a refuse-closed/no-op default, and an entry-point group. This module *is* the
commercial side — one function per hook, named after it, registered through
``[project.entry-points."digivault.commercial_hooks"]`` in
``digivault/pyproject.toml``. Nothing here is imported by MIT code; the
registration is data (``importlib.metadata``), so the import contract stays
green while a real install still enforces.

At L3 the implementations still live at their old MIT paths, so the functions
below are thin adapters that convert between a commercial type and the hook
contract (``hooks.McpTenantRefused``). L8 moves those modules into this package
and deletes the adapters: each one's own docstring names the leaf.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


# ── tenant path prefix (L8 moves tenant_scope.py into this package) ─────────
def enforce_tenant_path_prefix(
    tenant_slug: str | None, path_prefix: str | None, *, raw_map: str | None = None
) -> None:
    """Bind *path_prefix* to the caller's tenant, or refuse.

    ``tenant_scope`` raises ``HTTPException(403)`` for a real mismatch and
    ``HTTPException(503)`` for a map that is set but unusable; both propagate to
    FastAPI unchanged.
    """
    from digivault.tenant_scope import enforce_tenant_path_prefix as implementation

    implementation(tenant_slug, path_prefix, raw_map=raw_map)


def mapped_tenant_path_prefix(tenant_slug: str | None, *, raw_map: str | None = None) -> str | None:
    """The tenant's mapped vault prefix (``None`` when no map is configured)."""
    from digivault.tenant_scope import mapped_tenant_path_prefix as implementation

    return implementation(tenant_slug, raw_map=raw_map)


# ── MCP transport (L8 splits mcp_tenant.py) ─────────────────────────────────
def mcp_tenant_resolve(authorization: str | None, requested: str | None) -> str | None:
    """The ``path_prefix`` an MCP tool call may use, or :class:`McpTenantRefused`."""
    from digivault import hooks
    from digivault.mcp_tenant import McpTenantRefused, resolve_mcp_path_prefix

    try:
        return resolve_mcp_path_prefix(authorization, requested)
    except McpTenantRefused as exc:
        raise hooks.McpTenantRefused(str(exc)) from exc


# ── digikey auth + scopes ───────────────────────────────────────────────────
def digi_auth_middleware(app: Any) -> None:
    """Mount ``DigiAuthMiddleware`` on *app*, with digivault's path-scope map."""
    from digikey.integrations.service_middleware import DigiAuthMiddleware

    from digivault.path_scopes import digivault_path_scopes

    app.add_middleware(DigiAuthMiddleware, service="digivault", path_scopes=digivault_path_scopes)


def scope_grants_required(granted: list[str], required: list[str]) -> bool:
    """True when every required scope is granted (wildcard-aware)."""
    from digikey.scopes import scope_grants_required as implementation

    return implementation(granted, required)
