"""Licence hooks — the MIT side of the digigraph commercial seam (L3 of the r3 SPLIT PLAN).

``digigraph`` stays MIT, so it may never import the commercial package
(``digiquant``, ``digikey``, or the modules L4-L6 move into
``digigraph.commercial``). The sites that need that code — the three quant
graph nodes, the tenant corpus map, the hosted licence gates, the digikey auth
middleware, the MCP bearer verifier, the digiquant delegate tool, the
product-graph HTTP routes and the digiquant backtest-status vocabulary — call a
**hook** here instead, so no import edge remains for ``lint-imports`` or the AST
sweep in ``tests/contracts/test_licence_imports.py`` to find.

Two ways into the registry:

* :func:`register` — used by tests and by the throwaway probe in the contract
  suite.
* :func:`load_entrypoint_hooks` — the real path: ``digigraph.commercial``
  declares one entry point per hook in the ``digigraph.commercial_hooks``
  group, and the server calls this at startup. An entry-point load is *data*,
  not an import edge, which is exactly what keeps the contract green while a
  commercial install still gets real enforcement.

Every hook here has a default, and the default is either **no-op** (the MIT
build simply does not have the feature: no tenant routing, no delegate tool) or
**refuse-closed** (the MIT build cannot decide, so it refuses rather than
allowing what the commercial package would have refused). No default is ever
weaker than the implementation it stands in for: a plain request that never
asked for a commercial capability is untouched, and anything past that point
refuses.

The refusals are HTTP-shaped here rather than in a commercial module because
MIT must be able to refuse: :class:`LicenseScopeDenied` and
:func:`denial_response` are the 403 ``insufficient_license_scope`` contract the
MIT edge owns, and the commercial ``http_api/license_gate.py`` re-uses them
(commercial → MIT is the legal direction).
"""

from __future__ import annotations

import importlib.metadata
import logging
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fastapi import APIRouter, FastAPI
    from fastapi.responses import JSONResponse

    from digigraph.graph.state import WorkflowState

logger = logging.getLogger(__name__)

ENTRYPOINT_GROUP = "digigraph.commercial_hooks"
"""``importlib.metadata`` group ``digigraph.commercial`` registers its hooks in."""

COMMERCIAL_ABSENT = "commercial package not installed"
"""The refuse-closed node result — one string so a client sees one refusal."""

TENANT_CORPUS_MAP_ENV = "DIGI_TENANT_CORPUS_MAP"
"""The multi-tenant map. Unset means single-tenant, so no default needs to bind."""

LICENSE_CORPUS_SCOPE = "digisearch-corpus"
LICENSE_WEB_SEARCH_SCOPE = "hosted-web-search"
INSUFFICIENT_LICENSE_SCOPE = "insufficient_license_scope"

# The two headers ``digikey.license_edge.corpus_headers_requested`` reads. The
# MIT default has to know when a request asks for the hosted corpus capability
# without calling into digikey, so that a plain request stays untouched.
_CORPUS_HEADERS = ("x-digi-corpus-index", "x-digi-vault-prefix")

# Paths that answer without an auth implementation: liveness probes only. The
# endpoints are MIT and their contract is "200 without credentials".
_PUBLIC_PATHS = frozenset({"/health", "/healthz"})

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
    implementation, so ``backtest_success = digigraph.commercial.hooks:backtest_success``
    in ``digigraph.commercial``'s ``entry_points.txt`` is the whole wiring. A
    broken entry point is logged and skipped — one bad declaration must not stop
    the server, and the skipped hook keeps its refuse-closed default.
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
    ``workflow``, ``orchestration.builtin`` or an MCP entry point directly has to
    get real implementations too. Every such site calls this, which is a single
    registry check after the first call.
    """
    global _entrypoints_loaded
    if _entrypoints_loaded:
        return 0
    _entrypoints_loaded = True
    return load_entrypoint_hooks()


def _implementation(name: str) -> Callable[..., Any] | None:
    return _implementations.get(name)


# ── refusals ────────────────────────────────────────────────────────────────
class LicenseScopeDenied(Exception):
    """A hosted capability was requested without an authorizing license scope."""

    def __init__(self, missing_scope: str) -> None:
        super().__init__(missing_scope)
        self.missing_scope = missing_scope


def denial_response(missing_scope: str) -> JSONResponse:
    """Spec §7.3 refusal: 403 naming the missing scope (secret-free body).

    The body shape is the licence contract the edge published, so the
    commercial gate returns this same object rather than a second copy.
    """
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=403,
        content={
            "error": INSUFFICIENT_LICENSE_SCOPE,
            "message": (
                f"Hosted capability requires license scope '{missing_scope}'. "
                "Serve plain inference without the hosted headers, or provision a "
                "license that entitles this capability."
            ),
        },
    )


class CorpusMapError(RuntimeError):
    """``DIGI_TENANT_CORPUS_MAP`` is set but unusable — callers surface HTTP 503.

    Mirrors ``digigraph.corpus_routing.TenantCorpusMapError``: a set-but-broken
    map must never be treated as unset, because "unset" re-enables the
    client-supplied corpus headers the map exists to override.
    """


class McpAuthRefused(Exception):
    """An MCP tool call's bearer token could not be verified (or has no scope)."""


def _header(headers: Any, *names: str) -> str:
    """Read a header from a Starlette ``Headers`` or a plain mapping."""
    get = getattr(headers, "get", None)
    if not callable(get):
        return ""
    for name in names:
        value = get(name)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _tenant_map_configured() -> bool:
    return bool((os.environ.get(TENANT_CORPUS_MAP_ENV) or "").strip())


# ── graph nodes (commercial digiquant) ──────────────────────────────────────
def backtest_node(state: WorkflowState) -> dict:
    """Run the digiquant backtest node, or refuse when it is not installed."""
    implementation = _implementation("backtest_node")
    if implementation is None:
        return {"error": COMMERCIAL_ABSENT}
    return implementation(state)


def optimize_node(state: WorkflowState) -> dict:
    """Run the digiquant optimize node, or refuse when it is not installed."""
    implementation = _implementation("optimize_node")
    if implementation is None:
        return {"error": COMMERCIAL_ABSENT}
    return implementation(state)


def strategy_validator_node(state: WorkflowState) -> dict:
    """Validate quant inputs ahead of digiquant, or refuse when it is absent."""
    implementation = _implementation("strategy_validator_node")
    if implementation is None:
        return {"error": COMMERCIAL_ABSENT}
    return implementation(state)


# ── graph/state-adjacent vocabularies ───────────────────────────────────────
def backtest_success(backtest: Mapping[str, Any]) -> bool:
    """Whether a digiquant ``BacktestResult`` is a *completed* backtest.

    Refuse-closed: without the commercial status vocabulary this build cannot
    tell ``partial`` from ``error``, so it never reports success. A deployment
    that produced a backtest at all has digiquant, and therefore registers the
    real implementation from ``digigraph.commercial.backtest_status`` (L7).
    """
    implementation = _implementation("backtest_success")
    if implementation is None:
        return False
    return bool(implementation(backtest))


def profiling_questions(brief: Any, trading_profile: Any) -> list:
    """The profile questions a research brief should ask (``trading_profile``).

    No-op: the question set is part of the commercial trading-profile
    vocabulary, so a MIT build asks none.
    """
    implementation = _implementation("profiling_questions")
    if implementation is None:
        return []
    return list(implementation(brief, trading_profile))


# ── tenant corpus map (commercial enforcement) ──────────────────────────────
@dataclass(frozen=True)
class CorpusSelection:
    """The tenant corpus map's verdict for one request, in MIT-owned terms.

    The commercial map model (``digigraph.corpus_routing.TenantCorpusOverride``)
    cannot be imported here, so the hook hands back this frozen shape instead:
    the eight request fields MIT must write plus the raw map the skill lookup
    needs. ``map_configured`` is what tells MIT whether the map is authoritative
    (client headers ignored) or absent (single-tenant, headers may select).
    """

    map_configured: bool = False
    corpus_map: Any = None
    digisearch_index: str | None = None
    vault_path_prefix: str | None = None
    research_system_prompt: str | None = None
    lock_session_controls: bool = False
    digisearch_tools: Mapping[str, Any] = field(default_factory=dict)
    web_search_domains: tuple[str, ...] | None = None
    web_search_site: str | None = None
    web_search_page_corpus: str | None = None


_SELECTION_FIELDS = (
    "digisearch_index",
    "vault_path_prefix",
    "research_system_prompt",
    "lock_session_controls",
    "digisearch_tools",
    "web_search_domains",
    "web_search_site",
    "web_search_page_corpus",
)


def selection_from(override: Any, *, corpus_map: Any = None) -> CorpusSelection:
    """Build a :class:`CorpusSelection` from a commercial override object.

    The commercial implementation (and the L3 test registration that stands in
    for it) returns an object carrying the :data:`_SELECTION_FIELDS` attributes,
    so the mapping lives here once instead of in every registration.
    """
    values = {name: getattr(override, name, None) for name in _SELECTION_FIELDS}
    domains = values.get("web_search_domains")
    return CorpusSelection(
        map_configured=bool(corpus_map),
        corpus_map=corpus_map,
        digisearch_index=values["digisearch_index"],
        vault_path_prefix=values["vault_path_prefix"],
        research_system_prompt=values["research_system_prompt"],
        lock_session_controls=bool(values["lock_session_controls"]),
        digisearch_tools=values["digisearch_tools"] or {},
        web_search_domains=tuple(domains) if domains is not None else None,
        web_search_site=values["web_search_site"],
        web_search_page_corpus=values["web_search_page_corpus"],
    )


def corpus_map_load(headers: Any, tenant_slug: str | None) -> CorpusSelection:
    """Load the tenant corpus map and resolve this request's override.

    Default is empty — a MIT build has no tenant routing, which is the historic
    single-tenant behaviour — except when the map env var is set: that is a
    multi-tenant deployment this build cannot enforce, so it fails closed with
    :class:`CorpusMapError` (HTTP 503) rather than silently falling back to
    client-supplied headers.
    """
    implementation = _implementation("corpus_map_load")
    if implementation is not None:
        return implementation(headers, tenant_slug)
    if _tenant_map_configured():
        raise CorpusMapError(
            f"{TENANT_CORPUS_MAP_ENV} is set but the commercial package is not installed; "
            "refusing to route a tenant request without its map"
        )
    return CorpusSelection()


def tenant_skill_ids(tenant_slug: str | None, corpus_map: Any = None) -> tuple[str, ...]:
    """The skill document ids one tenant may read.

    No-op: a tenant's skill documents come from the map entry, so a build
    without the map has none — never "every document in the tree".
    """
    implementation = _implementation("tenant_skill_ids")
    if implementation is None:
        return ()
    return tuple(implementation(tenant_slug, corpus_map))


# ── hosted licence gates (commercial digikey) ───────────────────────────────
def enforce_web_search_license(headers: Any, *, enabled: bool) -> None:
    """Refuse web-search-gated turns without the ``hosted-web-search`` scope.

    *enabled* is the caller-resolved opt-in, so this gate never re-resolves it.
    Plain turns return silently, exactly as the commercial gate does; an opted-in
    turn refuses here because this build cannot verify the licence.
    """
    implementation = _implementation("enforce_web_search_license")
    if implementation is not None:
        implementation(headers, enabled=enabled)
        return
    if not enabled:
        return
    logger.warning(
        "license scope denied: missing=%s capability=web_search", LICENSE_WEB_SEARCH_SCOPE
    )
    raise LicenseScopeDenied(LICENSE_WEB_SEARCH_SCOPE)


def enforce_corpus_license(headers: Any, *, headers_effective: bool = True) -> None:
    """Refuse corpus/vault-routed turns without the ``digisearch-corpus`` scope.

    Returns silently when client corpus headers are not effective (a
    map-authoritative deployment ignores them) or absent (plain inference) —
    the same early returns as the commercial gate — and refuses otherwise.
    """
    implementation = _implementation("enforce_corpus_license")
    if implementation is not None:
        implementation(headers, headers_effective=headers_effective)
        return
    if not headers_effective or not corpus_headers_requested(headers):
        return
    logger.warning("license scope denied: missing=%s capability=corpus", LICENSE_CORPUS_SCOPE)
    raise LicenseScopeDenied(LICENSE_CORPUS_SCOPE)


def corpus_headers_requested(headers: Any) -> bool:
    """True when the request names a hosted corpus/vault, i.e. needs the scope."""
    return any(_header(headers, name) for name in _CORPUS_HEADERS)


def digi_auth_middleware(app: FastAPI) -> None:
    """Install the digikey auth middleware on *app*.

    Default is refuse-closed: a build without the auth implementation cannot
    authorize anything, so only the liveness probes answer and every other
    request gets 503 ``commercial_package_not_installed``. Serving those
    requests unauthenticated instead would be strictly weaker than the
    middleware this stands in for.
    """
    implementation = _implementation("digi_auth_middleware")
    if implementation is not None:
        implementation(app)
        return
    from fastapi.responses import JSONResponse
    from starlette.middleware.base import BaseHTTPMiddleware

    class _RefuseClosedAuth(BaseHTTPMiddleware):
        async def dispatch(self, request: Any, call_next: Any) -> Any:
            if request.url.path in _PUBLIC_PATHS:
                return await call_next(request)
            return JSONResponse(
                status_code=503,
                content={
                    "code": "commercial_package_not_installed",
                    "message": (
                        "Authentication is provided by the digigraph commercial package; "
                        "this build cannot verify a caller."
                    ),
                },
            )

    app.add_middleware(_RefuseClosedAuth)


def mcp_bearer_verify(token: str, required_scope: str) -> None:
    """Verify an MCP bearer token and its scope, or raise :class:`McpAuthRefused`.

    Refuse-closed: the digikey verification path is commercial, so a MIT build
    refuses every token it was asked to verify rather than trusting it.
    """
    implementation = _implementation("mcp_bearer_verify")
    if implementation is not None:
        implementation(token, required_scope)
        return
    raise McpAuthRefused(COMMERCIAL_ABSENT)


# ── orchestration/tooling ───────────────────────────────────────────────────
def register_delegate_tools(register_tool: Callable[..., Any]) -> None:
    """Register the digiquant delegate tool(s) with *register_tool*.

    Default registers nothing, matching ``federated_hub_enabled()`` false in a
    build with no digiquant. Callers gate this on the same flag.
    """
    implementation = _implementation("register_delegate_tools")
    if implementation is None:
        return
    implementation(register_tool)


# ── HTTP surface ────────────────────────────────────────────────────────────
def product_graphs_router() -> APIRouter:
    """The ``/v1/product_graphs`` routes, or the refuse-closed 404 stand-in.

    The product graphs are the digiquant research/portfolio chain, so a build
    without the commercial package answers 404 on both routes — the same answer
    a caller gets today when digiquant is not deployed.
    """
    implementation = _implementation("product_graphs_router")
    if implementation is not None:
        return implementation()

    from fastapi import APIRouter, HTTPException

    # The tag reproduces the v1 router's, so moving these routes behind the
    # hook changes no byte of docs/openapi/digigraph.json.
    router = APIRouter(prefix="/v1", tags=["openai-compatible"])

    def _unavailable() -> dict:
        raise HTTPException(status_code=404, detail=COMMERCIAL_ABSENT)

    router.add_api_route("/product_graphs", _unavailable, methods=["GET"])
    router.add_api_route("/product_graphs/{graph_name}/runs", _unavailable, methods=["POST"])
    return router
