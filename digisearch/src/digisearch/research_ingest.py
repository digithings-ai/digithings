"""research ``documents`` row → digisearch index (pull-based; idempotent chunk IDs).

:func:`ingest_research_payload` indexes a pre-fetched row; :func:`ingest_research_document`
fetches via Supabase then delegates. Chunk ids are ``(document_key, date, index)`` —
re-ingest replaces prior chunks for the same doc id.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from datetime import date as DateType
from datetime import datetime
from typing import Any, Mapping, Protocol

import httpx

from digisearch.chunking.factory import get_document_chunker
from digisearch.core.evidence_metadata import (
    merge_document_metadata_into_chunks,
    normalize_metadata_for_chroma,
)
from digisearch.core.models import Document
from digisearch.document_read_api import (
    DocumentDateMismatch,
    DocumentNotFound,
    DocumentReadConfig,
    iso_day,
    read_document,
)
from digisearch.ingestion.chunkers.base import Chunker
from digisearch.pipeline.ingest import index_chunks
from digisearch.search._stub import _stub_index

logger = logging.getLogger(__name__)


#: Default index name for research documents. Override with
#: ``DIGISEARCH_ATLAS_INDEX``. The stored Chroma/vector index id ``atlas`` is
#: frozen — already-written vectors keep that collection name.
RESEARCH_INDEX_NAME: str = os.environ.get("DIGISEARCH_ATLAS_INDEX", "atlas")

#: research chunk metadata fields that are filterable from the MCP tool.
RESEARCH_FILTERABLE_FIELDS: frozenset[str] = frozenset(
    {
        "date",  # ISO YYYY-MM-DD string (eq match)
        "date_ordinal",  # int YYYYMMDD (range match — gt/ge/lt/le)
        "doc_type",
        "segment",
        "sector",
        "run_type",
        "category",
        "asset_class",
        "document_key",
    }
)


class _ResearchRowSource(Protocol):
    """Minimal Supabase client surface for :func:`ingest_research_document`."""

    def table(self, name: str) -> Any:
        """Return a table query builder (Supabase client API)."""
        ...


@dataclass(frozen=True)
class IndexedDocument:
    """Result of ingesting one research document into digisearch."""

    document_key: str
    date: str
    doc_id: str
    chunks_created: int
    index_name: str
    metadata: dict[str, Any] = field(default_factory=dict)


def _iso_day_value(value: str | DateType) -> str:
    """The calendar day ``value`` names, as ``YYYY-MM-DD``.

    One rule for both row sources, borrowed from the read client, so a caller
    cannot get a silently truncated day out of one path and a refusal out of
    the other. A ``datetime`` is an instance of ``date``, so an ``isinstance``
    test alone lets it through and ``isoformat()`` then turns it into a
    timestamp, which matches no ``date`` column and would make the row go
    missing; only the date part is meant, so the clock time is dropped. A
    timestamp *string* is refused rather than cut to ten characters:
    ``2026-04-21T23:00:00-05:00`` is the 22nd in UTC.
    """
    if isinstance(value, datetime):
        value = value.date()
    return iso_day(value, "date")


def _ordinal_from_iso_date(value: str | DateType | None) -> int | None:
    """Convert ``YYYY-MM-DD`` (str or date) to ``YYYYMMDD`` int for range filters.

    Returns ``None`` for non-ISO inputs so downstream filters silently skip the
    field rather than raising — matches the existing
    :func:`digisearch.core.filter_apply.chunk_metadata_matches` philosophy of
    treating unparseable values as non-matches.
    """
    if value is None:
        return None
    if isinstance(value, DateType):
        return value.year * 10000 + value.month * 100 + value.day
    s = str(value).strip()[:10]
    if len(s) != 10 or s[4] != "-" or s[7] != "-":
        return None
    try:
        return int(s[:4]) * 10000 + int(s[5:7]) * 100 + int(s[8:10])
    except ValueError:
        return None


def _content_from_row(row: Mapping[str, Any]) -> str:
    """Extract searchable text from an research ``documents`` row.

    Prefers the ``content`` (markdown) column when populated; falls back to a
    canonicalized JSON dump of ``payload`` so chunk content stays stable across
    runs (sorted keys → identical text → embedding-cache hits on re-ingest).
    """
    content = row.get("content")
    if isinstance(content, str) and content.strip():
        return content
    payload = row.get("payload")
    if payload is None:
        return ""
    try:
        return json.dumps(payload, indent=2, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return str(payload)


def _extract_research_metadata(row: Mapping[str, Any]) -> dict[str, Any]:
    """Build the chunk-metadata dict from an research row.

    Captures every field listed in :data:`RESEARCH_FILTERABLE_FIELDS` plus a few
    useful lineage keys (``title``, ``source``). Drops ``None`` values so the
    Chroma serializer doesn't store empty cells.
    """
    date_value = row.get("date")
    date_iso = str(date_value)[:10] if date_value is not None else ""
    payload = row.get("payload")
    asset_class = payload.get("asset_class") if isinstance(payload, Mapping) else None

    raw: dict[str, Any] = {
        "source": "research",
        "date": date_iso or None,
        "date_ordinal": _ordinal_from_iso_date(date_value),
        "doc_type": row.get("doc_type"),
        "segment": row.get("segment"),
        "sector": row.get("sector"),
        "run_type": row.get("run_type"),
        "category": row.get("category"),
        "document_key": row.get("document_key"),
        "title": row.get("title"),
        "asset_class": asset_class,
    }
    return {k: v for k, v in raw.items() if v is not None and v != ""}


def _stable_doc_id(row: Mapping[str, Any]) -> str:
    """Deterministic ``Document.id`` from ``(date, document_key)``.

    Same row replayed → same id → :func:`ingest_research_payload` rewrites the
    same chunk slot rather than duplicating. UUID5 with the ``URL`` namespace
    keeps ids opaque while remaining deterministic.
    """
    date_iso = str(row.get("date") or "")[:10]
    document_key = str(row.get("document_key") or "")
    seed = f"research::{date_iso}::{document_key}"
    return f"research-{uuid.uuid5(uuid.NAMESPACE_URL, seed)}"


def _drop_existing_chunks(index_name: str, doc_id: str) -> int:
    """Remove any prior chunks for ``doc_id`` from the in-memory stub index.

    Returns the count removed. Real backends (Chroma, Azure) handle upsert via
    matching ids, but the stub append-only list needs a manual sweep. Lives
    here rather than in ``_stub.py`` because re-indexing semantics are an
    research-ingest concern, not a generic search concern.
    """
    chunks = _stub_index.get(index_name)
    if not chunks:
        return 0
    keep = [c for c in chunks if c.doc_id != doc_id]
    removed = len(chunks) - len(keep)
    if removed:
        _stub_index[index_name] = keep
    return removed


def ingest_research_payload(
    row: Mapping[str, Any],
    *,
    index_name: str | None = None,
    chunker: Chunker | None = None,
    source: str | None = None,
) -> IndexedDocument:
    """Index one research ``documents`` row into digisearch (pure function).

    Parameters
    ----------
    row:
        A pre-fetched ``documents`` row mapping with at minimum ``date`` and
        ``document_key``. ``content``, ``payload``, ``doc_type``, ``segment``,
        ``sector``, ``run_type``, ``category``, and ``title`` are honored when
        present.
    index_name:
        digisearch index to write into. Defaults to
        :data:`RESEARCH_INDEX_NAME` (``"research"`` unless the
        ``DIGISEARCH_ATLAS_INDEX`` env override is set).
    chunker:
        Optional chunker override for tests. Defaults to the document chunker
        selected by ``DIGISEARCH_CHUNKER`` (Chonkie semantic). research rows are
        flat research payloads with no structural segments, so this path
        deliberately does not use the ``SegmentAwareChunker`` that
        ``POST /ingest`` wraps.
    source:
        Lineage stamped on ``Document.source`` and folded into each chunk's
        ``path`` / ``source_url``. Defaults to the Supabase row address, which
        is true for a row read through a Supabase client; a reader over another
        transport passes its own scheme so citations do not claim a route the
        row never took.

    Returns
    -------
    IndexedDocument
        Counts and identifiers — useful for audit logging and the e2e tests.

    Raises
    ------
    ValueError
        When ``date`` or ``document_key`` is missing from ``row`` (the natural
        key for the upsert).
    """
    start = time.perf_counter()
    date_value = row.get("date")
    document_key = row.get("document_key")
    if not date_value or not document_key:
        raise ValueError("research row requires non-empty 'date' and 'document_key'")

    date_iso = str(date_value)[:10]
    target_index = (index_name or RESEARCH_INDEX_NAME).strip() or RESEARCH_INDEX_NAME
    used_chunker = chunker or get_document_chunker()

    doc_id = _stable_doc_id(row)
    metadata = _extract_research_metadata(row)
    content = _content_from_row(row)

    doc = Document(
        id=doc_id,
        content=content,
        source=source or f"supabase://documents/{date_value}/{document_key}",
        doc_type=str(row.get("doc_type") or "research_research"),
        metadata=dict(metadata),
        chunks=[],
    )

    chunks = used_chunker.chunk(doc)
    # Stable chunk IDs: same input → same ids → upsert by replacement.
    for idx, chunk in enumerate(chunks):
        chunk.id = f"research::{document_key}::{date_iso}::{idx}"
        chunk.doc_id = doc_id
    merge_document_metadata_into_chunks(doc, chunks)
    for chunk in chunks:
        chunk.metadata = normalize_metadata_for_chroma(chunk.metadata)

    removed = _drop_existing_chunks(target_index, doc_id)
    index_chunks(target_index, chunks)

    logger.info(
        "research_ingest done",
        extra={
            "operation": "ingest_research_payload",
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "outcome": "ok",
            "doc_id": doc_id,
            "document_key": document_key,
            "date": date_iso,
            "chunk_count": len(chunks),
            "chunks_replaced": removed,
            "index_name": target_index,
        },
    )

    return IndexedDocument(
        document_key=str(document_key),
        date=date_iso,
        doc_id=doc_id,
        chunks_created=len(chunks),
        index_name=target_index,
        metadata=dict(metadata),
    )


def fetch_research_row(
    client: _ResearchRowSource, date: str | DateType, document_key: str
) -> Mapping[str, Any] | None:
    """Pull one ``documents`` row by ``(date, document_key)``.

    Mirrors the Supabase access pattern in
    ``digiquant.research.supabase_io.load_prior_context`` — single ``.eq().eq()``
    filter, single-row select. Returns ``None`` when the row is absent so the
    caller can no-op rather than raise (publish failures + late triggers
    should not crash the indexer).

    A ``date`` that is not a calendar day raises
    :class:`~digisearch.document_read_api.DocumentDateRejected` instead, the
    same as :func:`fetch_research_row_from_app_api`: an absent row and a
    malformed argument are different problems, and the two row sources must
    not disagree about which one they were given.
    """
    date_str = _iso_day_value(date)
    resp = (
        client.table("documents")
        .select(
            "date, document_key, doc_type, segment, sector, run_type, category, title, payload, content"
        )
        .eq("date", date_str)
        .eq("document_key", document_key)
        .limit(1)
        .execute()
    )
    rows = list(getattr(resp, "data", None) or [])
    if not rows:
        return None
    return rows[0]


def ingest_research_document(
    client: _ResearchRowSource,
    date: str | DateType,
    document_key: str,
    *,
    index_name: str | None = None,
) -> IndexedDocument | None:
    """Fetch + index one research document by ``(date, document_key)``.

    Returns ``None`` if the row is missing (no chunks indexed). The natural
    way to call this is from a polling worker or directly from research's
    ``publish_phase`` once #57 lands a queue.

    A ``date`` that is not a calendar day raises
    :class:`~digisearch.document_read_api.DocumentDateRejected` instead: an
    absent row and a malformed argument are different problems, and this
    mirrors :func:`ingest_research_document_from_app_api`.
    """
    row = fetch_research_row(client, date, document_key)
    if row is None:
        logger.warning(
            "research_ingest skipped — row not found",
            extra={
                "operation": "ingest_research_document",
                "outcome": "skipped",
                "document_key": document_key,
                "date": str(date)[:10],
            },
        )
        return None
    return ingest_research_payload(row, index_name=index_name)


def fetch_research_row_from_app_api(
    config: DocumentReadConfig,
    date: str | DateType,
    document_key: str,
    *,
    client: httpx.Client | None = None,
) -> Mapping[str, Any] | None:
    """Pull one ``documents`` row through the authenticated app-api route (#33).

    Same contract as :func:`fetch_research_row` — a row mapping, or ``None``
    when there is nothing to index — but the row comes from the HTTP read
    route instead of a Supabase client.

    ``None`` covers two cases. A 404 is an absent row; the expected route makes
    an unknown key and another workspace's key indistinguishable (a server-side
    guarantee this client relies on but cannot test). A resolved row for a
    different date is the other: the read is addressed with ``date=``, so a
    route that ignores the filter (or a projection that lags it) gets ``None``
    and a warning that names both dates, never the wrong day's document indexed
    under this one.

    One exception to the ``None`` contract: a ``date`` that is not a calendar
    day at all raises :class:`DocumentDateRejected` rather than no-oping. An
    absent row and a caller's malformed argument are different problems, and
    swallowing the second hides a bug in the caller.
    """
    date_str = _iso_day_value(date)
    try:
        # Addressed, not merely checked: the route gets date=... so a resumed or
        # historical ingest reads the edition it named instead of the newest one.
        return read_document(config, document_key=document_key, at_date=date_str, client=client)
    except DocumentNotFound:
        return None
    except DocumentDateMismatch as exc:
        logger.warning(
            "research_ingest skipped — date mismatch",
            extra={
                "operation": "fetch_research_row_from_app_api",
                "outcome": "skipped",
                "document_key": document_key,
                "date": date_str,
                "detail": str(exc),
            },
        )
        return None


def ingest_research_document_from_app_api(
    config: DocumentReadConfig,
    date: str | DateType,
    document_key: str,
    *,
    index_name: str | None = None,
    client: httpx.Client | None = None,
) -> IndexedDocument | None:
    """Fetch via the app-api route and index, mirroring :func:`ingest_research_document`.

    Chunking, ids and metadata come from :func:`ingest_research_payload`, so the
    only difference from the Supabase-client path is where the row was read —
    including what a bad ``date`` does: it raises
    :class:`~digisearch.document_read_api.DocumentDateRejected` from either path
    rather than returning ``None``.
    """
    row = fetch_research_row_from_app_api(config, date, document_key, client=client)
    if row is None:
        logger.warning(
            "research_ingest skipped — row not found or wrong date",
            extra={
                "operation": "ingest_research_document_from_app_api",
                "outcome": "skipped",
                "document_key": document_key,
                "date": str(date)[:10],
            },
        )
        return None
    # The row did not come from Supabase, so it must not be cited as if it had.
    date_str = str(row.get("date") or date)[:10]
    return ingest_research_payload(
        row,
        index_name=index_name,
        source=f"app-api://documents/{date_str}/{document_key}",
    )


__all__ = [
    "RESEARCH_INDEX_NAME",
    "RESEARCH_FILTERABLE_FIELDS",
    "IndexedDocument",
    "fetch_research_row",
    "fetch_research_row_from_app_api",
    "ingest_research_document",
    "ingest_research_document_from_app_api",
    "ingest_research_payload",
]
