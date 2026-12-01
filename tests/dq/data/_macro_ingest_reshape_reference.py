"""Recorded pre-refactor reference implementation of the macro_ingest yfinance reshape.

VERBATIM copy of ``_yahoo_fx_pandas_to_long`` / ``_yahoo_fx_candles_pandas_to_long``
(and their two scalar helpers) from ``digiquant/data/prices/macro_ingest.py`` at
forge ``develop`` 7ae0f5d3c2, kept frozen so the parity test in
``test_macro_ingest_reshape_parity.py`` can run the OLD chained-``.iloc`` loop
against the NEW vectorized implementation on identical fixtures.

Do not "fix" this file to match the new code — it is the characterization oracle.
If the new implementation must change behavior, change the test, not this file.
"""

from __future__ import annotations

from datetime import UTC, datetime
from math import isfinite, isnan
from typing import Any


def _ref_finite_float(value: Any) -> float | None:
    """Coerce ``value`` to a finite float, or ``None`` when it cannot be one."""
    try:
        fval = float(value)
    except (TypeError, ValueError):
        return None
    return fval if isfinite(fval) else None


def _ref_utc_datetime(value: Any) -> datetime | None:
    """Coerce a frame timestamp to a tz-aware UTC datetime."""
    try:
        if hasattr(value, "to_pydatetime"):  # pandas Timestamp
            dt = value.to_pydatetime()
        elif isinstance(value, datetime):
            dt = value
        else:
            dt = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _ref_yahoo_fx_pandas_to_long(raw, yahoo_symbols: list[str]):
    """Convert yfinance's pandas frame to a long-format Polars DataFrame (loop)."""
    import polars as pl

    flat = raw.reset_index()
    cols = list(flat.columns)
    # Detect multi-symbol layout by tuple-typed column labels.
    is_multi = any(isinstance(c, tuple) for c in cols)
    records: list[dict[str, Any]] = []
    n_rows = len(flat)
    for i in range(n_rows):
        ts = flat.iloc[i, 0]
        obs_date = ts.date().isoformat() if hasattr(ts, "date") else str(ts)[:10]
        for sym in yahoo_symbols:
            col = ("Close", sym) if is_multi else "Close"
            if col not in cols:
                continue
            raw_val = flat.iloc[i][col]
            try:
                fval = float(raw_val)
            except (TypeError, ValueError):
                continue
            # float() already coerced the cell; isnan is the NaN test for a float.
            if isnan(fval):
                continue
            records.append({"obs_date": obs_date, "yahoo_symbol": sym, "close": fval})
    if not records:
        return pl.DataFrame(
            schema={"obs_date": pl.String, "yahoo_symbol": pl.String, "close": pl.Float64}
        )
    return pl.DataFrame(records)


def _ref_yahoo_fx_candles_pandas_to_long(raw, yahoo_symbols: list[str]):
    """Convert yfinance's intraday pandas frame to a long-format OHLC frame (loop)."""
    import polars as pl

    flat = raw.reset_index()
    cols = list(flat.columns)
    # Detect multi-symbol layout by tuple-typed column labels.
    is_multi = any(isinstance(c, tuple) for c in cols)
    records: list[dict[str, Any]] = []
    n_rows = len(flat)
    for i in range(n_rows):
        ts = _ref_utc_datetime(flat.iloc[i, 0])
        if ts is None:
            continue
        for sym in yahoo_symbols:
            values: list[float | None] = []
            for field in ("Open", "High", "Low", "Close"):
                col = (field, sym) if is_multi else field
                values.append(_ref_finite_float(flat.iloc[i][col]) if col in cols else None)
            if any(value is None for value in values):
                continue
            records.append(
                {
                    "ts": ts,
                    "yahoo_symbol": sym,
                    "open": values[0],
                    "high": values[1],
                    "low": values[2],
                    "close": values[3],
                }
            )
    if not records:
        return pl.DataFrame(
            schema={
                "ts": pl.Datetime("us", "UTC"),
                "yahoo_symbol": pl.String,
                "open": pl.Float64,
                "high": pl.Float64,
                "low": pl.Float64,
                "close": pl.Float64,
            }
        )
    return pl.DataFrame(records)
