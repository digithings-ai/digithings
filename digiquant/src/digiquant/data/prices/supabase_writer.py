"""Supabase upsert helpers for price_history / price_technicals / macro_series_observations
/ fx_intraday_observations.

``upsert_instruments_d1`` is the D1 sibling of ``upsert_instruments`` (#176).
Instrument identity leaves Supabase with the market-data cutover, so the same
``InstrumentMetadata.to_row()`` contract lands as one SQLite upsert per row
through an injected executor rather than through PostgREST.

Migration 127 drops ``price_history`` / ``price_technicals`` (#4053): the two
price helpers below are retained only as the flag-off body and cannot succeed
against the post-drop schema. ``macro_series_observations`` stays, and
``fx_intraday_observations`` (migration 130) is the FX desk grading feed.

Preserves the column contracts research still reads:

* ``price_history`` — ``{date, ticker, open, high, low, close, volume}``
* ``price_technicals`` — ``{date, ticker, <TECHNICAL_COLUMNS>}``
* ``macro_series_observations`` — ``{source, series_id, obs_date, value, unit, meta?}``
* ``fx_intraday_observations`` — ``{source, series_id, interval, ts, open, high, low, close}``

All audit payloads are passed through
:func:`digibase.audit.redact_mapping` before being emitted (per CLAUDE.md).

Every upsert below passes ``returning="minimal"``. postgrest-py defaults to
``ReturnMethod.representation``, which makes PostgREST answer every chunk POST
with the inserted rows in full — a body this module never reads, because each
helper counts its own input batch. Suppressing it makes a write cost zero
response bytes (REF-1835). Do not drop the keyword.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import polars as pl
from digibase.audit import redact_mapping

from digiquant.dashboard.instrument_metadata import InstrumentMetadata
from digiquant.data.prices import TECHNICAL_COLUMNS
from digiquant.data.prices._utils import call_with_retry as _call_with_retry
from digiquant.data.prices._utils import safe_float as _safe_float
from digiquant.data.prices._utils import safe_int as _safe_int

if TYPE_CHECKING:
    from digiquant.data.store.d1_executor import BoundStatement, SQLExecutor

DEFAULT_CHUNK = 500


class SupabaseLike(Protocol):
    """Structural type matching both ``supabase.Client`` and test fakes."""

    def table(self, name: str) -> Any:  # pragma: no cover - protocol
        ...


@dataclass(frozen=True)
class UpsertResult:
    table: str
    rows: int


def _chunks(rows: list[dict[str, Any]], chunk: int):
    for i in range(0, len(rows), chunk):
        yield rows[i : i + chunk]


def ohlcv_to_price_history_rows(df: pl.DataFrame, ticker: str) -> list[dict[str, Any]]:
    """Convert a Polars OHLCV frame into price_history row dicts."""
    if df.is_empty():
        return []
    lower = {c: c.lower() for c in df.columns if c != c.lower()}
    if lower:
        df = df.rename(lower)
    if "timestamp" not in df.columns:
        for alt in ("date", "datetime"):
            if alt in df.columns:
                df = df.rename({alt: "timestamp"})
                break
    rows: list[dict[str, Any]] = []
    for r in df.iter_rows(named=True):
        ts = r.get("timestamp")
        obs_date = ts.date().isoformat() if hasattr(ts, "date") else str(ts)[:10]
        close = _safe_float(r.get("close"))
        if close is None:
            continue
        rows.append(
            {
                "date": obs_date,
                "ticker": ticker,
                "open": _safe_float(r.get("open")),
                "high": _safe_float(r.get("high")),
                "low": _safe_float(r.get("low")),
                "close": close,
                "volume": _safe_int(r.get("volume")),
            }
        )
    return rows


def technicals_to_rows(
    df: pl.DataFrame, ticker: str, timestamps: pl.Series
) -> list[dict[str, Any]]:
    """Convert a technicals DataFrame into price_technicals row dicts.

    ``df`` columns must be a subset of :data:`TECHNICAL_COLUMNS`. ``timestamps``
    is a parallel Polars Series (one entry per row in ``df``).
    """
    if df.is_empty():
        return []
    if df.height != timestamps.len():
        raise ValueError("technicals rows and timestamps must have equal length")
    rows: list[dict[str, Any]] = []
    named = df.iter_rows(named=True)
    for ts, ind in zip(timestamps.to_list(), named, strict=True):
        obs_date = ts.date().isoformat() if hasattr(ts, "date") else str(ts)[:10]
        row: dict[str, Any] = {"date": obs_date, "ticker": ticker}
        for col in TECHNICAL_COLUMNS:
            if col not in ind:
                continue
            value = _safe_float(ind[col])
            # Omit rather than write NULL (#1752). A daily run fetches only a
            # trailing window, so long-window indicators (sma_200, zscore_200)
            # are None throughout their warmup. Emitting them as NULL upserts
            # over the previously-computed value and erases history; omitting
            # the key leaves the stored value untouched.
            if value is not None:
                row[col] = value
        # Drop rows where every indicator column is None (leading NaN window).
        if any(col in row for col in TECHNICAL_COLUMNS):
            rows.append(row)
    return rows


def upsert_price_history(
    client: SupabaseLike,
    rows: list[dict[str, Any]],
    *,
    chunk: int = DEFAULT_CHUNK,
) -> UpsertResult:
    if not rows:
        return UpsertResult(table="price_history", rows=0)
    total = 0
    for batch in _chunks(rows, chunk):
        _call_with_retry(
            lambda b=batch: client.table("price_history").upsert(b, returning="minimal").execute()
        )
        total += len(batch)
    _emit_audit("price_history", total)
    return UpsertResult(table="price_history", rows=total)


def upsert_instruments(
    client: SupabaseLike,
    instruments: list[InstrumentMetadata],
    *,
    chunk: int = DEFAULT_CHUNK,
) -> UpsertResult:
    """Upsert resolved canonical instrument rows by ticker."""
    if not instruments:
        return UpsertResult(table="instruments", rows=0)
    rows = [instrument.to_row() for instrument in instruments]
    total = 0
    for batch in _chunks(rows, chunk):
        _call_with_retry(
            lambda b=batch: (
                client.table("instruments")
                .upsert(b, on_conflict="ticker", returning="minimal")
                .execute()
            )
        )
        total += len(batch)
    _emit_audit("instruments", total)
    return UpsertResult(table="instruments", rows=total)


# ``InstrumentMetadata.to_row()`` is the column contract for both instrument
# writers. ``model_fields`` is that same ordered key set: it is read here rather
# than re-typed so a new field cannot drift out of the SQL silently.
_INSTRUMENT_COLUMNS: tuple[str, ...] = tuple(InstrumentMetadata.model_fields)

# ``SQLExecutor.batch`` preflights at 100 statements (d1_executor._BATCH_CAP),
# and one instrument row binds 13 parameters against its 100-parameter cap. A
# chunk above the statement cap is clamped, not rejected, so a >100-row run
# splits into atomic groups instead of failing preflight in the port.
_D1_STATEMENT_CAP = 100


def _instrument_upsert_statement(row: dict[str, Any]) -> "BoundStatement":
    """One ``ON CONFLICT(ticker)`` upsert for a single ``to_row()`` payload."""
    from digiquant.data.store.d1_executor import BoundStatement

    columns = tuple(row)
    if columns != _INSTRUMENT_COLUMNS:
        raise ValueError("instrument row does not match the to_row() contract")
    values: list[Any] = []
    for column in columns:
        value = row[column]
        if column == "provider_metadata":
            # D1 holds the provider payload as TEXT. Canonical key order keeps
            # the statement bytes identical across runs.
            value = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        values.append(value)
    assignments = ", ".join(
        column + " = excluded." + column for column in columns if column != "ticker"
    )
    sql = (
        "INSERT INTO instruments ("
        + ", ".join(columns)
        + ") VALUES ("
        + ", ".join("?" for _ in columns)
        + ") ON CONFLICT(ticker) DO UPDATE SET "
        + assignments
    )
    return BoundStatement(sql, tuple(values))


def upsert_instruments_d1(
    executor: "SQLExecutor",
    instruments: list[InstrumentMetadata],
    *,
    chunk: int = DEFAULT_CHUNK,
) -> UpsertResult:
    """Upsert resolved canonical instrument rows into D1 by ticker (#176).

    The D1 sibling of :func:`upsert_instruments`: same column contract, same
    result shape, one ``INSERT … ON CONFLICT(ticker) DO UPDATE`` per row instead
    of a PostgREST bulk POST. The executor is injected, so this helper owns no
    connection, credentials or retry policy — an upsert is idempotent, but a
    replay after ``CommitOutcomeUnknown`` stays the caller's decision.
    """
    if not instruments:
        return UpsertResult(table="instruments", rows=0)
    rows = [instrument.to_row() for instrument in instruments]
    total = 0
    for batch in _chunks(rows, min(chunk, _D1_STATEMENT_CAP)):
        executor.batch([_instrument_upsert_statement(row) for row in batch])
        total += len(batch)
    _emit_audit("instruments", total)
    return UpsertResult(table="instruments", rows=total)


def upsert_price_technicals(
    client: SupabaseLike,
    rows: list[dict[str, Any]],
    *,
    chunk: int = DEFAULT_CHUNK,
) -> UpsertResult:
    if not rows:
        return UpsertResult(table="price_technicals", rows=0)
    total = 0
    # technicals_to_rows omits indicator keys whose value is None (#1752), so a
    # batch can hold rows with differing key sets. PostgREST derives the column
    # list for a bulk upsert from the payload and rejects heterogeneous objects
    # (PGRST102), so group by key set and upsert each group on its own.
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(tuple(sorted(row)), []).append(row)
    for group in groups.values():
        for batch in _chunks(group, chunk):
            _call_with_retry(
                lambda b=batch: (
                    client.table("price_technicals").upsert(b, returning="minimal").execute()
                )
            )
            total += len(batch)
    _emit_audit("price_technicals", total)
    return UpsertResult(table="price_technicals", rows=total)


def upsert_macro_observations(
    client: SupabaseLike,
    rows: list[dict[str, Any]],
    *,
    chunk: int = DEFAULT_CHUNK,
) -> UpsertResult:
    if not rows:
        return UpsertResult(table="macro_series_observations", rows=0)
    total = 0
    for batch in _chunks(rows, chunk):
        _call_with_retry(
            lambda b=batch: (
                client.table("macro_series_observations")
                .upsert(b, on_conflict="source,series_id,obs_date", returning="minimal")
                .execute()
            )
        )
        total += len(batch)
    _emit_audit("macro_series_observations", total)
    return UpsertResult(table="macro_series_observations", rows=total)


def upsert_fx_intraday_observations(
    client: SupabaseLike,
    rows: list[dict[str, Any]],
    *,
    chunk: int = DEFAULT_CHUNK,
) -> UpsertResult:
    """Upsert intraday FX candles on ``(source, series_id, interval, ts)``.

    ``interval`` is the yfinance bar length ('1h', '5m', …) and is part of the
    key because coarser and finer bars share their :00 opens — a 5m upsert must
    not overwrite the 1h candle at the same ``ts``. Yahoo re-serves the trailing
    partial candle on every refresh, so re-running the writer replaces the same
    key's OHLC with the settled values instead of accumulating duplicates.
    """
    if not rows:
        return UpsertResult(table="fx_intraday_observations", rows=0)
    total = 0
    for batch in _chunks(rows, chunk):
        _call_with_retry(
            lambda b=batch: (
                client.table("fx_intraday_observations")
                .upsert(b, on_conflict="source,series_id,interval,ts", returning="minimal")
                .execute()
            )
        )
        total += len(batch)
    _emit_audit("fx_intraday_observations", total)
    return UpsertResult(table="fx_intraday_observations", rows=total)


def _emit_audit(table: str, rows: int) -> None:
    """Redacted audit record hook — structured for downstream log sinks.

    We never log row bodies (may contain licensed data per vendor ToS). We do
    redact the payload even though no secret-keyed fields are present, to
    guarantee the invariant at the call site.
    """
    redact_mapping({"table": table, "rows": rows, "operation": "upsert"})


def build_supabase_client(url: str | None, key: str | None):  # pragma: no cover - thin wrapper
    """Thin factory; returns ``None`` when creds are missing (matches legacy)."""
    if not url or not key:
        return None
    from supabase import create_client  # type: ignore[import-not-found]

    return create_client(url, key)


__all__ = [
    "DEFAULT_CHUNK",
    "SupabaseLike",
    "UpsertResult",
    "build_supabase_client",
    "ohlcv_to_price_history_rows",
    "technicals_to_rows",
    "upsert_fx_intraday_observations",
    "upsert_instruments",
    "upsert_instruments_d1",
    "upsert_macro_observations",
    "upsert_price_history",
    "upsert_price_technicals",
]
