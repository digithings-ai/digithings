"""Search index router with pluggable backend registry (DESLOP-016 / SIMP-021).

Backends are tried in registration order: Azure, then Vectorize, then Chroma,
then the local SQLite exact-scan index. Vectorize/Azure/Chroma return a
:class:`SearchResponse` when configured. A configured backend that fails to serve
a query raises a ``SearchBackendError`` (deliberately not a member of
``_BACKEND_ERRORS``) which propagates out of :func:`query_index` instead of falling
through to the next backend and silently answering from a different corpus
(#3909). Vectorize raises its own ``VectorizeBackendError`` for the same reason.
"Not configured" paths return ``None`` so the router can continue; an explicitly
selected backend that is not configured fails at startup in ``backend_require``.
The in-memory stub runs only when ``DIGISEARCH_ALLOW_STUB=1`` (tests); stub
branches are intentional fail-closed test hooks, not dead code.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from dataclasses import replace
from typing import TYPE_CHECKING, Callable

from digisearch.backend_require import (
    _env_truthy,
    _first_env,
    _warn_legacy_env,
    selected_index_backend,
)
from digisearch.core.models import Chunk, Query, Result, SearchResponse
from digisearch.core.standard_hits import (
    BACKEND_CHROMA,
    BACKEND_SQLITE,
    BACKEND_STUB,
    BACKEND_VECTORIZE,
)
from digisearch.indexes.backends.backend_errors import CorpusNotSeededError, SearchBackendError
from digisearch.indexes.backends.vectorize_errors import VectorizeBackendError
from digisearch.tenant_index_scope import parse_index_list

if TYPE_CHECKING:
    from digisearch.search.reranker import Reranker

logger = logging.getLogger(__name__)

_BackendFn = Callable[[Query, str], "SearchResponse | None"]
_backends: list[_BackendFn] = []

_BACKEND_ERRORS = (ImportError, OSError, RuntimeError, TypeError, ValueError)

#: Comma-separated index names the current boot's seed failed to populate, set by
#: the stack's ``start_digisearch.sh``. Empty/absent means seeded, so this guard
#: is inert everywhere but that deployment (#5045).
UNSEEDED_INDEXES_ENV = "DIGISEARCH_UNSEEDED_INDEXES"


def unseeded_indexes() -> frozenset[str]:
    """Indexes this boot's seed could not populate.

    Read per call rather than cached at import: tests set it around individual
    requests, and a container's value is fixed for its whole life anyway.
    """
    raw = os.environ.get(UNSEEDED_INDEXES_ENV, "")
    return frozenset(name.strip() for name in raw.split(",") if name.strip())


def guard_unseeded(index_names: list[str]) -> None:
    """Refuse to serve from a collection this boot's seed never populated.

    Raises :class:`CorpusNotSeededError` naming the offending indexes. Partial
    failure only takes down the indexes that actually failed.
    """
    missing = sorted(set(index_names) & unseeded_indexes())
    if missing:
        raise CorpusNotSeededError(missing)


def register_backend(fn: _BackendFn) -> _BackendFn:
    """Register a search backend. Backends are tried in registration order."""
    _backends.append(fn)
    return fn


@register_backend
def _azure_backend(query: Query, index_name: str) -> SearchResponse | None:
    """Azure AI Search backend. Active when AZURE_SEARCH_ENDPOINT is configured."""
    if selected_index_backend() not in (None, "azure"):
        return None
    try:
        from digisearch.indexes.backends.azure_search import is_azure_configured, query_azure

        if not is_azure_configured():
            return None
        return query_azure(query, index_name)
    except ImportError:
        return None
    except _BACKEND_ERRORS as exc:
        logger.warning("Azure backend error: %s", exc)
        raise SearchBackendError(f"azure backend error: {exc}") from exc


@register_backend
def _vectorize_backend(query: Query, index_name: str) -> SearchResponse | None:
    """Cloudflare Vectorize backend. Active when CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN
    are set (falls back to the legacy VECTORIZE_*, then D1_*, names -- see `_first_env`).

    Vectorize is the authoritative remote index once configured: any failure here
    (HTTP error, application-level failure, missing dependency) is wrapped as
    `VectorizeBackendError` and re-raised. That type is deliberately absent from
    `_BACKEND_ERRORS`, so `query_index` cannot catch it and fall through to Chroma --
    a configured, failing remote index must never be answered from a different
    corpus with no error surfaced to the caller.

    The `VectorizeBackend` import itself lives inside the `try` (not just the query
    call) so an `ImportError` there -- a missing dependency, a broken transitive
    import -- is wrapped the same as every other failure. `VectorizeBackendError` is
    imported at module level from `vectorize_errors` (not from `vectorize` itself)
    precisely so it stays available to wrap that failure: a failed
    `from vectorize import VectorizeBackend, VectorizeBackendError` binds neither
    name, so referencing `VectorizeBackendError` in the `except` clause would raise
    `UnboundLocalError` instead if it were imported from the same failing module.
    """
    if selected_index_backend() not in (None, "vectorize"):
        return None
    _warn_legacy_env("CLOUDFLARE_ACCOUNT_ID", "VECTORIZE_ACCOUNT_ID", "D1_ACCOUNT_ID")
    _warn_legacy_env("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN")
    account_id = _first_env("CLOUDFLARE_ACCOUNT_ID", "VECTORIZE_ACCOUNT_ID", "D1_ACCOUNT_ID")
    api_token = _first_env("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN")
    if not account_id or not api_token:
        return None

    try:
        from digisearch.indexes.backends.vectorize import VectorizeBackend

        backend = VectorizeBackend(
            index_name,
            account_id=account_id,
            api_token=api_token,
            embedding_provider=_embedding_provider_for(index_name, account_id, api_token),
        )
        results = backend.query(query)
    except Exception as exc:
        # str(exc) carries the underlying failure detail (e.g. "vectorize query
        # failed (500): boom"); VectorizeBackend never puts the API token in a
        # raised message, so re-raising it here cannot leak one either.
        raise VectorizeBackendError(str(exc)) from exc
    return SearchResponse(results=list(results), facets=None, backend=BACKEND_VECTORIZE)


def _workers_ai_indexes() -> frozenset[str]:
    """Indexes written by the corpus-index worker with bge-m3 (1024-dim).

    ``DIGISEARCH_WORKERS_AI_INDEXES`` is a comma list. Those indexes are queried
    with the Workers AI bge-m3 embedder; every other index keeps the configured
    default provider, so 384-dim MiniLM indexes are untouched.
    """
    raw = os.environ.get("DIGISEARCH_WORKERS_AI_INDEXES", "")
    return frozenset(n.strip() for n in raw.split(",") if n.strip())


def _embedding_provider_for(index_name: str, account_id: str, api_token: str) -> object:
    if index_name in _workers_ai_indexes():
        from digisearch.embedding.providers.workers_ai import WorkersAiEmbedder

        # Prefer a dedicated embed endpoint when set, so the Vectorize token does
        # not also need Workers AI permission.
        embed_url = os.environ.get("DIGISEARCH_BGE_M3_EMBED_URL", "").strip()
        embed_token = os.environ.get("DIGISEARCH_BGE_M3_EMBED_TOKEN", "").strip()
        if embed_url and embed_token:
            return WorkersAiEmbedder(url=embed_url, api_token=embed_token)
        return WorkersAiEmbedder(account_id=account_id, api_token=api_token)
    return _resolved_embedding_provider()


def _resolved_embedding_provider() -> object:
    """Same configured provider the ingest pipeline uses (raw, not cache-wrapped)."""
    from digisearch.embedding.factory import resolve_backend_embedding_provider

    return resolve_backend_embedding_provider()


@register_backend
def _chroma_backend(query: Query, index_name: str) -> SearchResponse | None:
    """ChromaDB backend. Active when selected and CHROMA_PATH/HOST is set."""
    if selected_index_backend() not in (None, "chroma"):
        return None
    chroma_path = os.environ.get("CHROMA_PATH")
    chroma_host = os.environ.get("CHROMA_HOST")
    if not chroma_path and not chroma_host:
        return None
    try:
        from digisearch.indexes.factory import get_index

        port_raw = os.environ.get("CHROMA_PORT", "8000").strip() or "8000"
        backend = get_index(
            index_name,
            backend="chroma",
            persist_path=chroma_path,
            embedding_provider=_resolved_embedding_provider(),
            chroma_host=chroma_host,
            chroma_port=int(port_raw),
        )
        results = backend.query(query)
        return SearchResponse(results=list(results), facets=None, backend=BACKEND_CHROMA)
    except ImportError as exc:
        raise SearchBackendError(
            "chroma backend is selected but chromadb is not installed; "
            "install digisearch[chroma] or select DIGISEARCH_INDEX_BACKEND=sqlite"
        ) from exc
    except _BACKEND_ERRORS as exc:
        logger.warning("Chroma backend error: %s", exc)
        raise SearchBackendError(f"chroma backend error: {exc}") from exc


_SQLITE_BACKENDS: dict[tuple[str, str], object] = {}


def _sqlite_backend_for(index_name: str) -> object:
    """Process-scoped SQLite backend, keyed by resolved file and collection.

    Rebuilding the backend per query re-ran ``mkdir``/``connect``/schema and
    leaked a connection; the default backend must be cheap to hit.
    """
    from digisearch.indexes.backends.sqlite_exact import _db_path
    from digisearch.indexes.factory import get_index

    path = str(_db_path(None))
    key = (path, index_name)
    backend = _SQLITE_BACKENDS.get(key)
    if backend is None:
        backend = get_index(
            index_name,
            backend="sqlite",
            embedding_provider=_resolved_embedding_provider(),
        )
        _SQLITE_BACKENDS[key] = backend
    return backend


@register_backend
def _sqlite_backend(query: Query, index_name: str) -> SearchResponse | None:
    """Local exact-scan backend. The default when no remote/Chroma is selected."""
    explicit = selected_index_backend()
    if explicit not in (None, "sqlite"):
        return None
    # Unit tests use the in-memory stub; never let the local default shadow it.
    if _env_truthy("DIGISEARCH_ALLOW_STUB"):
        return None
    # If a legacy remote is configured, its registered backend is authoritative.
    if explicit is None:
        if os.environ.get("CHROMA_PATH") or os.environ.get("CHROMA_HOST"):
            return None
        if os.environ.get("AZURE_SEARCH_ENDPOINT", "").strip():
            return None
        if _first_env(
            "CLOUDFLARE_ACCOUNT_ID", "VECTORIZE_ACCOUNT_ID", "D1_ACCOUNT_ID"
        ) and _first_env("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN"):
            return None
    try:
        backend = _sqlite_backend_for(index_name)
        results, total = backend.query_with_total(query)  # type: ignore[attr-defined]
        return SearchResponse(
            results=list(results),
            facets=None,
            backend=BACKEND_SQLITE,
            total_count=total,
        )
    except (sqlite3.Error, ImportError, OSError, RuntimeError, TypeError, ValueError) as exc:
        logger.warning("SQLite backend error: %s", exc)
        raise SearchBackendError(f"sqlite backend error: {exc}") from exc


_stub_index: dict[str, list[Chunk]] = {"default": []}

# Process-scoped Reranker instances so BGE CrossEncoder is not reloaded per query.
_reranker_by_provider: dict[str, Reranker] = {}


def _get_reranker(provider: str) -> Reranker:
    from digisearch.search.reranker import Reranker as _Reranker

    cached = _reranker_by_provider.get(provider)
    if cached is not None:
        return cached
    reranker = _Reranker(provider=provider)
    _reranker_by_provider[provider] = reranker
    return reranker


def _maybe_rerank(query: Query, resp: SearchResponse) -> SearchResponse:
    """Optional second-pass rerank gated by DIGISEARCH_RERANK_ENABLED (#2441).

    Off by default. ``Query.skip_rerank`` suppresses even when the flag is on
    (fetch_all pagination shares this call chain and must not reorder pages).
    """
    if query.skip_rerank or not _env_truthy("DIGISEARCH_RERANK_ENABLED"):
        return resp
    if not resp.results:
        return resp

    provider = (os.environ.get("DIGISEARCH_RERANK_PROVIDER") or "bge").strip().lower() or "bge"
    reranker = _get_reranker(provider)
    # Reranker providers rebuild Result objects (chunk/score/rank only), which
    # would silently drop #5045 index provenance. Snapshot it by chunk id and
    # restore after rerank; observability only — order and scores come from the
    # reranker untouched. (source_doc loss on this path is pre-existing.)
    provenance = {r.chunk.id: r.index_names for r in resp.results if r.index_names}
    resp.results = reranker.rerank(query.text, resp.results, top_n=query.top_k)
    for result in resp.results:
        if not result.index_names:
            result.index_names = provenance.get(result.chunk.id)
    return resp


def _rrf_merge_results(
    results_list: list[tuple[str, list[Result]]], top_k: int | None, k: int = 60
) -> list[Result]:
    """Merge per-index result lists with RRF (multi-index fan-out).

    Each entry is ``(index_name, results)``. Merged hits carry provenance in
    ``Result.index_names``: every contributing index name, in fan-out order,
    deduped — a chunk present in two indexes records both (#5045). The index
    name on a result's own ``index_names`` (stamped by ``_query_single_index``)
    wins over the tuple name, which is the fallback for direct callers.

    Rank falls back to position when a backend leaves ``Result.rank`` unset.
    """
    scored: dict[str, list] = {}
    for index_name, results in results_list:
        for position, result in enumerate(results):
            rank = result.rank if result.rank is not None else position + 1
            names = list(result.index_names) if result.index_names else [index_name]
            entry = scored.get(result.chunk.id)
            if entry is None:
                scored[result.chunk.id] = [result, 1.0 / (k + rank), names]
            else:
                entry[1] += 1.0 / (k + rank)
                entry[2].extend(name for name in names if name not in entry[2])
    ranked = sorted(scored.values(), key=lambda item: item[1], reverse=True)
    merged = [
        Result(
            chunk=result.chunk,
            score=score,
            source_doc=result.source_doc,
            rank=index + 1,
            index_names=names,
        )
        for index, (result, score, names) in enumerate(ranked)
    ]
    return merged[:top_k] if top_k else merged


def _with_index_name(resp: SearchResponse, index_name: str) -> SearchResponse:
    """Stamp index provenance on a single-index response (#5045, observability only).

    Sets ``SearchResponse.index_names`` and, on every hit that does not already
    carry provenance, ``Result.index_names = [index_name]``. The index name is the
    Chroma collection name (strictly 1:1), so it is the correct corpus label.
    Mutates and returns ``resp``; touches no field that affects scoring or order.
    """
    for result in resp.results:
        if not result.index_names:
            result.index_names = [index_name]
    resp.index_names = [index_name]
    resp.index_backends = {index_name: resp.backend}
    return resp


def _leg_is_complete(response: SearchResponse, page_size: int, skip: int = 0) -> bool:
    """True when *response* holds every match that leg can return.

    A reported total wins. A later page with no total already dropped a prefix,
    so it is not the whole leg. A short first page with no total means the leg
    stopped early, except when the backend truncates before the page ends: a Vectorize
    page clamped at MAX_TOP_K 50 is not exhaustive when it lands exactly on
    the clamp, and a Chroma page is not exhaustive when skip+top_k needs more
    than the 100-result cap (the over-fetch was capped, so a short page is a
    prefix, not the leg). A full page with no total is not the end of the leg.
    """
    if response.total_count is not None:
        return len(response.results) >= response.total_count
    # No reported total. A later page has already dropped a prefix, so it is
    # not the whole match set (Chroma's offset is a capped over-fetch; Vectorize
    # has no offset and raises instead of returning this page).
    if max(int(skip or 0), 0) > 0:
        return False
    backend = response.backend or ""
    if backend == BACKEND_VECTORIZE:
        try:
            from digisearch.indexes.backends.vectorize import MAX_TOP_K as _vmax
        except ImportError:
            _vmax = 50
        effective = min(max(int(page_size or 0), 1), int(_vmax))
        return len(response.results) < effective
    if backend in (BACKEND_CHROMA, BACKEND_SQLITE):
        n = min(max(int(page_size or 0), 0), 100)
        if n <= 0:
            return True
        if max(int(skip or 0), 0) + n > 100:
            return False
        return len(response.results) < n
    return len(response.results) < max(page_size, 1)


def _read_fanout_leg(query: Query, index_name: str) -> SearchResponse:
    """Read one leg for fan-out fusion.

    The caller's skip/top_k pass through untouched so backends that apply
    pagination themselves (Vectorize raises on skip>0, Chroma over-fetches
    skip+top_k capped at 100, Azure applies skip/include_total_count) serve
    the requested page. Only the in-memory stub -- which scans every match --
    is full-read in one pass (skip=0, top_k=total) so the fused ranking can be
    sliced afterwards. Other backends are never re-read with top_k=total: for
    Azure that fuses a <=1000 prefix as the whole leg.
    """
    page_size = max(int(query.top_k or 0), 0)
    probe = replace(query, include_total_count=True)
    first = _query_single_index(probe, index_name)
    if first.backend != BACKEND_STUB:
        return first
    total = first.total_count
    if total is None:
        return _query_single_index(
            replace(
                query,
                skip=0,
                top_k=max(page_size, 10000),
                include_total_count=True,
            ),
            index_name,
        )
    if len(first.results) >= total:
        return first
    if int(total) <= 0:
        return first
    return _query_single_index(
        replace(query, skip=0, top_k=int(total), include_total_count=True),
        index_name,
    )


def _query_single_index(query: Query, index_name: str) -> SearchResponse:
    """Route one index name through registered backends (no rerank; caller applies it)."""
    start = time.perf_counter()
    for backend in _backends:
        try:
            resp = backend(query, index_name)
        except _BACKEND_ERRORS as exc:
            logger.warning(
                "Backend %s raised unexpectedly: %s",
                backend.__name__,
                exc,
                extra={
                    "operation": "query_index",
                    "duration_ms": int((time.perf_counter() - start) * 1000),
                    "outcome": "error",
                    "backend": backend.__name__,
                    "index_name": index_name,
                },
            )
            resp = None
        if resp is not None:
            logger.info(
                "query dispatched",
                extra={
                    "operation": "query_index",
                    "duration_ms": int((time.perf_counter() - start) * 1000),
                    "outcome": "ok",
                    "backend": getattr(resp, "backend", None) or backend.__name__,
                    "index_name": index_name,
                    "result_count": len(resp.results),
                    "top_k": query.top_k,
                },
            )
            return _with_index_name(resp, index_name)

    allow_stub = os.environ.get("DIGISEARCH_ALLOW_STUB", "0").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if not allow_stub:
        logger.info(
            "no backend handled query",
            extra={
                "operation": "query_index",
                "duration_ms": int((time.perf_counter() - start) * 1000),
                "outcome": "ok",
                "index_name": index_name,
                "result_count": 0,
                "backend": None,
            },
        )
        return _with_index_name(SearchResponse(results=[], facets=None, backend=None), index_name)

    chunks = _stub_index.get(index_name, [])
    if not chunks:
        return _with_index_name(
            SearchResponse(
                results=[],
                facets=None,
                backend=BACKEND_STUB,
                total_count=0 if query.include_total_count else None,
            ),
            index_name,
        )

    logger.warning(
        "DIGISEARCH_ALLOW_STUB=1: in-memory substring index for '%s' (not for production).",
        index_name,
    )
    from digisearch.core.filter_apply import chunk_metadata_matches
    from digisearch.core.workspace_filter import chunk_matches_workspace

    structured = None
    fd = query.filters or {}
    if isinstance(fd.get("structured"), list):
        structured = fd["structured"]
    text_lower = query.text.lower()
    matches: list[Chunk] = []
    for c in chunks:
        if text_lower not in c.content.lower():
            continue
        if structured and not chunk_metadata_matches(structured, c.metadata):
            continue
        if not chunk_matches_workspace(c.metadata, query.workspace_id):
            continue
        matches.append(c)
    start = max(int(query.skip or 0), 0)
    page_size = max(int(query.top_k or 0), 0)
    page = matches[start : start + page_size]
    out = [Result(chunk=c, score=0.9, rank=index) for index, c in enumerate(page, start=1)]
    total = len(matches) if query.include_total_count else None
    return _with_index_name(
        SearchResponse(results=out, facets=None, backend=BACKEND_STUB, total_count=total),
        index_name,
    )


def query_index(query: Query, index_name: str = "default") -> SearchResponse:
    """Route a query through registered backends; optional in-memory stub when explicitly enabled.

    A comma-separated ``index_name`` (e.g. ``"help,tickets"``) fans
    out to each index and merges with RRF, so one tenant can serve docs plus
    tickets without routing changes upstream. Backend errors still propagate
    per index (fail-closed, never answered from a different corpus).

    ``None`` or ``""`` means ``"default"``. Any other value must be a comma list
    of plain index names (:func:`~digisearch.tenant_index_scope.parse_index_list`):
    a blank list such as ``" , "`` or a name that is not ``[a-z0-9][a-z0-9_-]*``
    raises :class:`~digisearch.tenant_index_scope.InvalidIndexName` (a
    ``ValueError``) instead of falling back to the default index or reaching a
    backend.
    """
    names = parse_index_list(index_name or "default")
    guard_unseeded(names)
    if len(names) == 1:
        return _maybe_rerank(query, _query_single_index(query, names[0]))
    logger.info(
        "fan-out query",
        extra={
            "operation": "query_index",
            "outcome": "ok",
            "index_names": names,
            "top_k": query.top_k,
        },
    )
    # One fused ranking for every page. Stub legs are read in full (the stub
    # scans every match in memory), then the fused list is sliced by the
    # caller's skip/top_k. Remote legs already applied the caller's skip, so
    # their pages are fused and truncated -- never sliced a second time.
    skip = max(int(query.skip or 0), 0)
    page_size = max(int(query.top_k or 0), 0)
    responses = [_read_fanout_leg(query, name) for name in names]
    merged = _rrf_merge_results(
        [(name, response.results) for name, response in zip(names, responses)],
        top_k=None,
    )
    if all(response.backend == BACKEND_STUB for response in responses):
        window = merged[skip : skip + page_size] if page_size else []
    else:
        window = merged[:page_size] if page_size else []
    page = [
        Result(
            chunk=result.chunk,
            score=result.score,
            source_doc=result.source_doc,
            index_names=result.index_names,
            rank=index,
        )
        for index, result in enumerate(window, start=1)
    ]
    total_count = None
    if query.include_total_count and all(
        _leg_is_complete(response, page_size, skip) for response in responses
    ):
        total_count = len(merged)
    index_backends = {name: response.backend for name, response in zip(names, responses)}
    return _maybe_rerank(
        query,
        SearchResponse(
            results=page,
            facets=None,
            backend="multi",
            index_names=names,
            index_backends=index_backends,
            total_count=total_count,
        ),
    )


def _stub_add_chunks(index_name: str, chunks: list[Chunk]) -> None:
    """Add chunks to in-memory stub index (tests / DIGISEARCH_ALLOW_STUB only)."""
    _stub_index.setdefault(index_name, []).extend(chunks)


def _add_vectorize(index_name: str, chunks: list[Chunk], account: str, token: str) -> str:
    from digisearch.indexes.backends.vectorize import VectorizeBackend

    backend = VectorizeBackend(
        index_name,
        account_id=account,
        api_token=token,
        embedding_provider=_resolved_embedding_provider(),
    )
    backend.add(chunks)
    return BACKEND_VECTORIZE


def _add_chroma(
    index_name: str,
    chunks: list[Chunk],
    *,
    persist_path: str | None,
    chroma_host: str | None,
) -> str:
    from digisearch.indexes.factory import get_index

    port_raw = os.environ.get("CHROMA_PORT", "8000").strip() or "8000"
    try:
        backend = get_index(
            index_name,
            backend="chroma",
            persist_path=persist_path,
            embedding_provider=_resolved_embedding_provider(),
            chroma_host=chroma_host,
            chroma_port=int(port_raw),
        )
    except ImportError as exc:
        raise RuntimeError("Chroma backend unavailable; install digisearch[chroma]") from exc
    backend.add(chunks)
    return BACKEND_CHROMA


def _add_sqlite(index_name: str, chunks: list[Chunk]) -> str:
    try:
        backend = _sqlite_backend_for(index_name)
        backend.add(chunks)  # type: ignore[attr-defined]
    except sqlite3.Error as exc:
        raise SearchBackendError(f"sqlite ingest failed for {index_name!r}: {exc}") from exc
    return BACKEND_SQLITE


def route_add_chunks(index_name: str, chunks: list[Chunk]) -> str | None:
    """Route ingest to the selected backend, defaulting to local SQLite.

    Returns backend id (``vectorize`` / ``chroma`` / ``sqlite`` / ``stub``) or
    raises when the selected backend is not configured.
    """
    if not chunks:
        return None

    explicit = selected_index_backend()
    allow_stub = _env_truthy("DIGISEARCH_ALLOW_STUB")
    if explicit == "stub":
        if not allow_stub:
            raise RuntimeError("DIGISEARCH_INDEX_BACKEND=stub requires DIGISEARCH_ALLOW_STUB=1")
        _stub_add_chunks(index_name, chunks)
        return BACKEND_STUB
    if explicit == "sqlite":
        return _add_sqlite(index_name, chunks)
    if explicit == "chroma":
        path = os.environ.get("CHROMA_PATH")
        host = os.environ.get("CHROMA_HOST")
        if not path and not host:
            raise RuntimeError(
                "DIGISEARCH_INDEX_BACKEND=chroma requires CHROMA_PATH or CHROMA_HOST"
            )
        return _add_chroma(index_name, chunks, persist_path=path, chroma_host=host)
    if explicit == "vectorize":
        account = _first_env("CLOUDFLARE_ACCOUNT_ID", "VECTORIZE_ACCOUNT_ID", "D1_ACCOUNT_ID")
        token = _first_env("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN")
        if not account or not token:
            raise RuntimeError(
                "DIGISEARCH_INDEX_BACKEND=vectorize requires CLOUDFLARE_ACCOUNT_ID and "
                "CLOUDFLARE_API_TOKEN (or legacy VECTORIZE_*/D1_* names)"
            )
        return _add_vectorize(index_name, chunks, account, token)
    if explicit == "azure":
        raise RuntimeError(
            "Azure AI Search is query-only in digisearch; ingest is not implemented for that backend"
        )
    if os.environ.get("AZURE_SEARCH_ENDPOINT", "").strip():
        raise RuntimeError(
            "Azure AI Search is configured but ingest is query-only; set "
            "DIGISEARCH_INDEX_BACKEND to a writable backend so ingest and query "
            "cannot target different corpora"
        )

    _warn_legacy_env("CLOUDFLARE_ACCOUNT_ID", "VECTORIZE_ACCOUNT_ID", "D1_ACCOUNT_ID")
    _warn_legacy_env("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN")
    vectorize_account = _first_env("CLOUDFLARE_ACCOUNT_ID", "VECTORIZE_ACCOUNT_ID", "D1_ACCOUNT_ID")
    vectorize_token = _first_env("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN")
    if vectorize_account and vectorize_token:
        return _add_vectorize(index_name, chunks, vectorize_account, vectorize_token)

    chroma_path = os.environ.get("CHROMA_PATH")
    chroma_host = os.environ.get("CHROMA_HOST")
    if chroma_path or chroma_host:
        return _add_chroma(index_name, chunks, persist_path=chroma_path, chroma_host=chroma_host)

    if allow_stub:
        _stub_add_chunks(index_name, chunks)
        return BACKEND_STUB

    return _add_sqlite(index_name, chunks)


def add_chunks(index_name: str, chunks: list[Chunk]) -> None:
    """Add chunks via :func:`route_add_chunks` (Vectorize, Chroma, or stub)."""
    route_add_chunks(index_name, chunks)


def _leg_chunk_count(index_name: str, backend: str | None) -> int | None:
    """Read-only occupancy for one index leg on *backend*, or ``None`` when unobservable."""
    if backend == BACKEND_STUB:
        return len(_stub_index.get(index_name, []))
    if backend == BACKEND_SQLITE:
        from digisearch.indexes.backends.sqlite_exact import (
            SQLiteExactBackend,
            _db_path,
            sqlite_collection_count,
        )

        key = (str(_db_path(None)), index_name)
        cached = _SQLITE_BACKENDS.get(key)
        if isinstance(cached, SQLiteExactBackend):
            try:
                return cached.count()
            except (OSError, sqlite3.Error) as exc:
                logger.debug("sqlite cached occupancy check failed for %r: %s", index_name, exc)
                return None
        return sqlite_collection_count(index_name)
    return None


def response_indexes_are_empty(response: SearchResponse) -> bool | None:
    """Confirm whether every queried index leg in *response* has zero stored chunks.

    Returns ``True`` only when occupancy is confirmed to be 0 for every leg
    using the backend that actually served that leg. Returns ``False`` when any
    confirmed leg is populated. Returns ``None`` when any leg's occupancy is
    unobservable (e.g. remote Azure/Vectorize/Chroma), per-leg backend identity
    is missing, or a read-only occupancy check fails.
    """
    if response.index_backends:
        leg_backends = response.index_backends
    elif response.index_names and response.backend and response.backend != "multi":
        leg_backends = {name: response.backend for name in response.index_names}
    else:
        return None
    if not leg_backends:
        return None
    counts = [_leg_chunk_count(name, backend) for name, backend in leg_backends.items()]
    if any(count is not None and count > 0 for count in counts):
        return False
    if all(count == 0 for count in counts):
        return True
    return None


def get_stub_index() -> dict[str, list[Chunk]]:
    """Expose for tests."""
    return _stub_index
